"""Controlled adaptive onboarding state machine and deterministic configuration actions."""

from __future__ import annotations

from datetime import UTC, datetime
import json
import logging
import re
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.services.ai_provider import AIProviderError, AIProviderService
from app.storage.interfaces import (
    AgentPreferences,
    IntegrationPermissions,
    OnboardingAnswerRecord,
    OnboardingState,
    PrimaryFocus,
    ProfileStore,
    UserProfileRecord,
)

logger = logging.getLogger(__name__)

AnswerType = Literal["single_select", "multi_select", "short_text", "time_window"]

_TIME_WINDOW_RE = re.compile(r"\b([01]?\d|2[0-3]):([0-5]\d)\s*(?:-|to|–)\s*([01]?\d|2[0-3]):([0-5]\d)\b")


class QuestionOption(BaseModel):
    id: str
    label: str
    description: str | None = None


class QuestionDefinition(BaseModel):
    """Structured onboarding step definition."""

    question_id: str
    question_text: str
    moki_prompt: str
    answer_type: AnswerType
    available_options: list[QuestionOption] = Field(default_factory=list)
    required: bool = True
    skip_allowed: bool = False
    allow_free_text: bool = True
    placeholder: str | None = None
    validation_rules: dict[str, Any] = Field(default_factory=dict)
    next_question_rules: dict[str, str] = Field(default_factory=dict)
    resulting_profile_updates: list[str] = Field(default_factory=list)
    resulting_configuration_actions: list[str] = Field(default_factory=list)


class OnboardingProgress(BaseModel):
    answered_count: int
    estimated_total: int
    percent: int
    can_go_back: bool


class OnboardingStepResponse(BaseModel):
    profile: UserProfileRecord
    current_question: QuestionDefinition | None
    progress: OnboardingProgress
    applied_actions: list[str] = Field(default_factory=list)


_BASE_QUESTIONS: dict[str, QuestionDefinition] = {
    "focus": QuestionDefinition(
        question_id="focus",
        question_text="What would you mainly like Moki to help you manage?",
        moki_prompt="Hi! I'm Moki. Before we dive in, tell me what kind of week we're organising together.",
        answer_type="single_select",
        available_options=[
            QuestionOption(id="studies", label="Studies", description="Courses, assignments, exams & study plans"),
            QuestionOption(id="professional", label="Professional work", description="Projects, meetings, updates & deadlines"),
            QuestionOption(id="personal", label="Personal responsibilities", description="Goals, routines, errands & life admin"),
            QuestionOption(id="multiple", label="Multiple areas", description="Mix of studies, work, or personal"),
        ],
        required=True,
        skip_allowed=False,
        allow_free_text=True,
        placeholder="Or describe your situation in a sentence…",
        validation_rules={"allowed": ["studies", "professional", "personal", "multiple"]},
        next_question_rules={
            "studies": "study_context",
            "professional": "work_role",
            "personal": "personal_goals",
            "multiple": "multi_areas",
        },
        resulting_profile_updates=["primary_focus"],
        resulting_configuration_actions=["configure_pip_categories", "configure_moki_goals"],
    ),
    "multi_areas": QuestionDefinition(
        question_id="multi_areas",
        question_text="Which areas matter most right now?",
        moki_prompt="Got it — let's keep setup lean and focus only on the areas you actively juggle.",
        answer_type="multi_select",
        available_options=[
            QuestionOption(id="studies", label="Studies"),
            QuestionOption(id="professional", label="Professional work"),
            QuestionOption(id="personal", label="Personal responsibilities"),
        ],
        required=True,
        skip_allowed=False,
        allow_free_text=True,
        placeholder="Select all that apply or type them…",
        validation_rules={"min_items": 1, "allowed": ["studies", "professional", "personal"]},
        next_question_rules={"conditional": "first_selected_branch"},
        resulting_profile_updates=["agent_preferences.moki.responsibilities"],
        resulting_configuration_actions=["merge_pip_categories"],
    ),
    "study_context": QuestionDefinition(
        question_id="study_context",
        question_text="What are you studying, and which main subjects or deadlines should we track?",
        moki_prompt="Nice! Knowing your subjects helps Scout prioritise reliable sources and Pip tag your assignments.",
        answer_type="short_text",
        available_options=[
            QuestionOption(id="Computer Science & Engineering", label="Computer Science & Engineering"),
            QuestionOption(id="Business & Economics", label="Business & Economics"),
            QuestionOption(id="Sciences & Medicine", label="Sciences & Medicine"),
            QuestionOption(id="Arts & Humanities", label="Arts & Humanities"),
        ],
        required=False,
        skip_allowed=True,
        allow_free_text=True,
        placeholder="e.g. B.Tech CS — Algorithms, ML project, finals in May",
        validation_rules={"max_length": 240},
        next_question_rules={"default": "study_planning"},
        resulting_profile_updates=["role_or_context", "agent_preferences.scout.research_interests"],
        resulting_configuration_actions=["enable_academic_scout_sources"],
    ),
    "study_planning": QuestionDefinition(
        question_id="study_planning",
        question_text="How should Sunny schedule your study and exam prep blocks?",
        moki_prompt="Everyone focuses differently — how do you like your study sessions paced?",
        answer_type="single_select",
        available_options=[
            QuestionOption(
                id="deep_work_blocks",
                label="Long focused blocks",
                description="90–120 min uninterrupted study sessions",
            ),
            QuestionOption(
                id="balanced",
                label="Balanced daily sessions",
                description="Steady 45–60 min blocks with breathing room",
            ),
            QuestionOption(
                id="light_buffers",
                label="Short bursts with breaks",
                description="Quick 25–45 min sprints with buffers",
            ),
        ],
        required=True,
        skip_allowed=True,
        allow_free_text=True,
        validation_rules={"allowed": ["deep_work_blocks", "balanced", "light_buffers"]},
        next_question_rules={"conditional": "next_after_studies"},
        resulting_profile_updates=[
            "agent_preferences.sunny.schedule_style",
            "agent_preferences.pip.priority_bias",
        ],
        resulting_configuration_actions=["configure_sunny_study_style", "configure_pip_deadline_bias"],
    ),
    "work_role": QuestionDefinition(
        question_id="work_role",
        question_text="What kind of work or projects do you handle?",
        moki_prompt="Tell me a little about your role so Pip organises projects cleanly and Scout keeps research sharp.",
        answer_type="short_text",
        available_options=[
            QuestionOption(id="Engineering & Product", label="Engineering & Product"),
            QuestionOption(id="Operations & Management", label="Operations & Management"),
            QuestionOption(id="Design & Creative", label="Design & Creative"),
            QuestionOption(id="Research & Consulting", label="Research & Consulting"),
        ],
        required=False,
        skip_allowed=True,
        allow_free_text=True,
        placeholder="e.g. Product Engineer — client sprints & architecture reviews",
        validation_rules={"max_length": 240},
        next_question_rules={"conditional": "next_after_work"},
        resulting_profile_updates=["role_or_context", "agent_preferences.scout.research_interests"],
        resulting_configuration_actions=["configure_work_project_categories"],
    ),
    "personal_goals": QuestionDefinition(
        question_id="personal_goals",
        question_text="Which personal goals or recurring routines should Sunny protect?",
        moki_prompt="What matters outside of deadlines that you want to keep space for?",
        answer_type="short_text",
        available_options=[
            QuestionOption(id="Fitness & health routines", label="Fitness & health routines"),
            QuestionOption(id="Skill building & reading", label="Skill building & reading"),
            QuestionOption(id="Home & life admin", label="Home & life admin"),
            QuestionOption(id="Side projects & creative time", label="Side projects & creative time"),
        ],
        required=False,
        skip_allowed=True,
        allow_free_text=True,
        placeholder="e.g. Gym 4x/week, evening reading, weekend errands",
        validation_rules={"max_length": 240},
        next_question_rules={"default": "communication_style"},
        resulting_profile_updates=[
            "agent_preferences.moki.main_goals",
            "agent_preferences.sunny.protected_routine_notes",
        ],
        resulting_configuration_actions=["configure_personal_routine_goals"],
    ),
    "communication_style": QuestionDefinition(
        question_id="communication_style",
        question_text="How should Echo & Moki write and reply for you?",
        moki_prompt="Almost done! Pick the tone and length that feels natural when I summarise or draft messages.",
        answer_type="single_select",
        available_options=[
            QuestionOption(id="concise_professional", label="Concise & professional", description="Short, crisp, executive-ready"),
            QuestionOption(id="warm_balanced", label="Warm & balanced", description="Friendly, clear, moderate detail"),
            QuestionOption(id="casual_brief", label="Casual & brief", description="Relaxed, direct, zero fluff"),
            QuestionOption(id="detailed_executive", label="Detailed & structured", description="Thorough context and clear sections"),
        ],
        required=True,
        skip_allowed=True,
        allow_free_text=True,
        validation_rules={
            "allowed": [
                "concise_professional",
                "warm_balanced",
                "casual_brief",
                "detailed_executive",
            ]
        },
        next_question_rules={"default": "schedule_window"},
        resulting_profile_updates=[
            "agent_preferences.echo.tone",
            "agent_preferences.echo.response_length",
            "agent_preferences.moki.interaction_style",
        ],
        resulting_configuration_actions=["configure_echo_and_moki_style"],
    ),
    "schedule_window": QuestionDefinition(
        question_id="schedule_window",
        question_text="What hours work best when Sunny plans your week?",
        moki_prompt="Sunny respects your off-hours. Pick a preferred daily planning window (or type e.g. `08:30-19:00`).",
        answer_type="time_window",
        available_options=[
            QuestionOption(id="morning", label="Early bird · 07:00–17:00"),
            QuestionOption(id="standard", label="Standard day · 09:00–18:00"),
            QuestionOption(id="evening", label="Late starter · 11:00–21:00"),
            QuestionOption(id="flexible", label="Wide window · 06:00–22:30"),
        ],
        required=True,
        skip_allowed=True,
        allow_free_text=True,
        placeholder="Or enter HH:MM-HH:MM (e.g. 08:30-18:30)",
        next_question_rules={"default": "proactive_and_integrations"},
        resulting_profile_updates=[
            "agent_preferences.sunny.work_start",
            "agent_preferences.sunny.work_end",
        ],
        resulting_configuration_actions=["configure_sunny_planning_hours"],
    ),
    "proactive_and_integrations": QuestionDefinition(
        question_id="proactive_and_integrations",
        question_text="Would you like proactive reminders or future email & calendar integration readiness?",
        moki_prompt="One last thing — choose whether Moki should nudge you proactively or note future integrations (external access stays off until you explicitly connect an account).",
        answer_type="multi_select",
        available_options=[
            QuestionOption(
                id="proactive_suggestions",
                label="Proactive workload & deadline nudges",
                description="Let Moki highlight upcoming crunches",
            ),
            QuestionOption(
                id="calendar_interest",
                label="Google / academic calendar readiness",
                description="Prepare calendar sync preferences (off until connected)",
            ),
            QuestionOption(
                id="gmail_interest",
                label="Gmail notification reading readiness",
                description="Prepare email alert preferences (off until connected)",
            ),
            QuestionOption(
                id="keep_manual",
                label="Keep everything manual for now",
                description="Only act when I ask directly",
            ),
        ],
        required=False,
        skip_allowed=True,
        allow_free_text=True,
        next_question_rules={"default": "COMPLETE"},
        resulting_profile_updates=[
            "agent_preferences.moki.proactive_suggestions",
            "integration_permissions",
        ],
        resulting_configuration_actions=["configure_proactive_and_integration_flags"],
    ),
}

_WINDOW_PRESETS: dict[str, tuple[str, str]] = {
    "morning": ("07:00", "17:00"),
    "standard": ("09:00", "18:00"),
    "evening": ("11:00", "21:00"),
    "flexible": ("06:00", "22:30"),
}


def _dedupe_str_list(items: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        cleaned = item.strip()
        if cleaned and cleaned.lower() not in seen:
            seen.add(cleaned.lower())
            out.append(cleaned)
    return out


def _deterministic_interpret(
    question: QuestionDefinition,
    raw_answer: Any,
) -> tuple[Any, str | None]:
    """Deterministically normalize structured or free-text answers into validated formats."""
    qid = question.question_id

    if qid == "focus":
        if isinstance(raw_answer, str):
            text = raw_answer.strip().lower()
            if text in ("studies", "professional", "personal", "multiple"):
                return text, None
            hits: list[str] = []
            if any(k in text for k in ("study", "studies", "student", "college", "university", "exam", "course", "school")):
                hits.append("studies")
            if any(k in text for k in ("work", "job", "project", "client", "office", "career", "team", "startup", "engineer")):
                hits.append("professional")
            if any(k in text for k in ("personal", "home", "habit", "fitness", "health", "life", "errand")):
                hits.append("personal")
            if "multiple" in text or "all" in text or "both" in text or len(hits) > 1:
                return "multiple", f"Interpreted as multiple focus areas ({', '.join(hits) or 'mixed'})."
            if len(hits) == 1:
                return hits[0], f"Interpreted primary focus as {hits[0]}."

    if qid == "multi_areas":
        allowed = {"studies", "professional", "personal"}
        if isinstance(raw_answer, list):
            cleaned = [str(x).strip().lower() for x in raw_answer if str(x).strip().lower() in allowed]
            if cleaned:
                return _dedupe_str_list(cleaned), None
        elif isinstance(raw_answer, str):
            text = raw_answer.lower()
            picked = [opt for opt in ("studies", "professional", "personal") if opt in text or (opt == "studies" and "study" in text) or (opt == "professional" and "work" in text)]
            if picked:
                return picked, f"Selected areas: {', '.join(picked)}."

    if qid == "study_planning" and isinstance(raw_answer, str):
        text = raw_answer.strip().lower()
        if text in ("deep_work_blocks", "balanced", "light_buffers"):
            return text, None
        if any(k in text for k in ("deep", "long", "90", "uninterrupted", "focus")):
            return "deep_work_blocks", "Set Sunny to long deep-work study blocks."
        if any(k in text for k in ("short", "burst", "pomodoro", "break", "sprint")):
            return "light_buffers", "Set Sunny to short study bursts with buffers."
        if "balanc" in text or "steady" in text:
            return "balanced", "Set Sunny to balanced daily sessions."

    if qid == "communication_style" and isinstance(raw_answer, str):
        text = raw_answer.strip().lower()
        if text in ("concise_professional", "warm_balanced", "casual_brief", "detailed_executive"):
            return text, None
        if "casual" in text or "relaxed" in text:
            return "casual_brief", "Configured casual & brief style."
        if "detail" in text or "thorough" in text or "structur" in text:
            return "detailed_executive", "Configured detailed & structured style."
        if "concise" in text or "short" in text or "brief" in text or "professional" in text:
            return "concise_professional", "Configured concise & professional style."
        if "warm" in text or "friendly" in text or "balanc" in text:
            return "warm_balanced", "Configured warm & balanced style."

    if qid == "schedule_window" and isinstance(raw_answer, str):
        text = raw_answer.strip().lower()
        if text in _WINDOW_PRESETS:
            return text, None
        match = _TIME_WINDOW_RE.search(text)
        if match:
            start_h, start_m, end_h, end_m = match.groups()
            start = f"{int(start_h):02d}:{start_m}"
            end = f"{int(end_h):02d}:{end_m}"
            if end > start:
                return {"start": start, "end": end}, f"Set planning hours to {start}–{end}."
            raise ValueError("End time must be later than start time.")
        if any(k in text for k in ("morning", "early")):
            return "morning", "Selected morning hours (07:00–17:00)."
        if any(k in text for k in ("evening", "late", "night", "afternoon")):
            return "evening", "Selected afternoon/evening hours (11:00–21:00)."
        if "standard" in text or "9" in text:
            return "standard", "Selected standard workday hours (09:00–18:00)."
        if "flex" in text or "wide" in text or "any" in text:
            return "flexible", "Selected wide flexible hours (06:00–22:30)."

    if qid == "proactive_and_integrations":
        allowed = {"proactive_suggestions", "calendar_interest", "gmail_interest", "keep_manual"}
        if isinstance(raw_answer, list):
            cleaned = [str(x).strip().lower() for x in raw_answer if str(x).strip().lower() in allowed]
            return _dedupe_str_list(cleaned), None
        if isinstance(raw_answer, str):
            text = raw_answer.lower()
            picked: list[str] = []
            if any(k in text for k in ("proactive", "nudge", "remind", "yes")):
                picked.append("proactive_suggestions")
            if "calendar" in text or "academic" in text:
                picked.append("calendar_interest")
            if "gmail" in text or "email" in text:
                picked.append("gmail_interest")
            if "manual" in text or "no" == text.strip() or "none" == text.strip():
                picked = ["keep_manual"]
            if picked:
                return picked, None

    if question.answer_type == "short_text":
        if isinstance(raw_answer, list):
            joined = ", ".join(str(x).strip() for x in raw_answer if str(x).strip())
            return joined[:240], None
        if isinstance(raw_answer, str):
            cleaned = raw_answer.strip()
            if not cleaned:
                raise ValueError("Please provide an answer or skip this optional step.")
            return cleaned[:240], None

    raise ValueError(f"Unsupported or invalid answer for '{question.question_id}'.")


def _selected_areas_from_answers(answers: dict[str, OnboardingAnswerRecord]) -> list[str]:
    focus_rec = answers.get("focus")
    if focus_rec is None:
        return []
    focus_val = str(focus_rec.answer)
    if focus_val in ("studies", "professional", "personal"):
        return [focus_val]
    if focus_val == "multiple":
        multi_rec = answers.get("multi_areas")
        if multi_rec and isinstance(multi_rec.answer, list):
            return [str(x) for x in multi_rec.answer]
    return []


def _compute_next_question_id(
    current_qid: str,
    answers: dict[str, OnboardingAnswerRecord],
    skipped: set[str],
) -> str | None:
    areas = _selected_areas_from_answers(answers)

    if current_qid == "focus":
        focus_val = str(answers["focus"].answer)
        if focus_val == "multiple":
            return "multi_areas"
        if focus_val == "studies":
            return "study_context"
        if focus_val == "professional":
            return "work_role"
        if focus_val == "personal":
            return "personal_goals"

    if current_qid == "multi_areas":
        if "studies" in areas:
            return "study_context"
        if "professional" in areas:
            return "work_role"
        if "personal" in areas:
            return "personal_goals"
        return "communication_style"

    if current_qid == "study_context":
        return "study_planning"

    if current_qid == "study_planning":
        if "professional" in areas:
            return "work_role"
        if "personal" in areas:
            return "personal_goals"
        return "communication_style"

    if current_qid == "work_role":
        if "personal" in areas:
            return "personal_goals"
        return "communication_style"

    if current_qid == "personal_goals":
        return "communication_style"

    if current_qid == "communication_style":
        return "schedule_window"

    if current_qid == "schedule_window":
        return "proactive_and_integrations"

    if current_qid == "proactive_and_integrations":
        return None

    return None


def _estimate_total_questions(answers: dict[str, OnboardingAnswerRecord]) -> int:
    focus_rec = answers.get("focus")
    if focus_rec is None:
        return 5
    focus_val = str(focus_rec.answer)
    if focus_val == "studies":
        return 6  # focus, study_context, study_planning, communication_style, schedule_window, proactive_and_integrations
    if focus_val in ("professional", "personal"):
        return 5  # focus, role/goals, communication_style, schedule_window, proactive_and_integrations
    if focus_val == "multiple":
        areas = _selected_areas_from_answers(answers)
        extra = 0
        if "studies" in areas:
            extra += 2
        if "professional" in areas:
            extra += 1
        if "personal" in areas:
            extra += 1
        return 2 + max(extra, 1) + 3  # focus + multi_areas + branch steps + 3 closing steps
    return 5


def _build_question_for_context(
    qid: str,
    profile: UserProfileRecord,
) -> QuestionDefinition:
    base = _BASE_QUESTIONS[qid].model_copy(deep=True)
    if qid == "proactive_and_integrations":
        if profile.primary_focus == "studies":
            base.question_text = (
                "Would you like proactive study nudges or future academic email & calendar readiness?"
            )
            base.available_options[1].label = "Academic / Google calendar readiness"
            base.available_options[2].label = "Academic / Gmail notification reading readiness"
    return base


def _recompute_profile_from_answers(profile: UserProfileRecord) -> tuple[UserProfileRecord, list[str]]:
    """Deterministically apply all stored onboarding answers into profile & agent preferences."""
    answers = profile.onboarding_state.answers
    prefs = AgentPreferences()
    perms = IntegrationPermissions()
    primary_focus: PrimaryFocus | None = None
    role_or_context: str | None = None
    actions: list[str] = []

    if "focus" in answers:
        f_val = str(answers["focus"].answer)
        if f_val in ("studies", "professional", "personal", "multiple"):
            primary_focus = f_val  # type: ignore[assignment]
            if f_val == "studies":
                prefs.pip.task_categories.extend(["Assignments", "Exams", "Study Blocks"])
                prefs.moki.main_goals.append("Stay on top of coursework and deadlines")
                prefs.scout.source_quality = "academic_and_official"
                actions.append("Enabled academic task categories for Pip and scholarly source focus for Scout")
            elif f_val == "professional":
                prefs.pip.task_categories.extend(["Projects", "Meetings", "Deliverables"])
                prefs.moki.main_goals.append("Keep work projects and deliverables organised")
                actions.append("Configured project & meeting categories for Pip")
            elif f_val == "personal":
                prefs.pip.task_categories.extend(["Personal Goals", "Routines", "Errands"])
                prefs.moki.main_goals.append("Protect personal routines and goals")
                actions.append("Configured personal routine & goal categories for Pip")
            elif f_val == "multiple":
                prefs.moki.main_goals.append("Balance multiple focus areas cleanly")
                actions.append("Enabled multi-area coordination in Moki")

    if "multi_areas" in answers and isinstance(answers["multi_areas"].answer, list):
        areas = [str(a) for a in answers["multi_areas"].answer]
        prefs.moki.responsibilities = _dedupe_str_list(areas)
        if "studies" in areas:
            prefs.pip.task_categories.extend(["Assignments", "Exams", "Study Blocks"])
            prefs.scout.source_quality = "academic_and_official"
        if "professional" in areas:
            prefs.pip.task_categories.extend(["Projects", "Meetings", "Deliverables"])
        if "personal" in areas:
            prefs.pip.task_categories.extend(["Personal Goals", "Routines", "Errands"])
        actions.append(f"Prepared Pip categories for {', '.join(areas)}")

    if "study_context" in answers:
        ctx = str(answers["study_context"].answer).strip()
        if ctx:
            role_or_context = ctx
            prefs.scout.research_interests.append(ctx)
            prefs.scout.research_depth = "deep"
            actions.append(f"Added '{ctx}' to Scout research interests")

    if "study_planning" in answers:
        style = str(answers["study_planning"].answer)
        if style in ("deep_work_blocks", "balanced", "light_buffers"):
            prefs.sunny.schedule_style = style  # type: ignore[assignment]
            prefs.pip.priority_bias = "deadline_driven"
            prefs.pip.reminder_style = "early_warnings"
            actions.append(f"Set Sunny schedule style to '{style}' and Pip priority bias to deadline-driven")

    if "work_role" in answers:
        work = str(answers["work_role"].answer).strip()
        if work:
            role_or_context = f"{role_or_context} · {work}" if role_or_context else work
            prefs.scout.research_interests.append(work)
            actions.append(f"Saved work context '{work}' for Moki and Scout")

    if "personal_goals" in answers:
        goal_text = str(answers["personal_goals"].answer).strip()
        if goal_text:
            prefs.moki.main_goals.append(goal_text)
            prefs.sunny.protected_routine_notes.append(goal_text)
            actions.append(f"Saved personal routine goal '{goal_text}' for Sunny & Moki")

    if "communication_style" in answers:
        c_val = str(answers["communication_style"].answer)
        if c_val == "concise_professional":
            prefs.echo.tone = "professional"
            prefs.echo.response_length = "concise"
            prefs.echo.formality = "formal"
            prefs.moki.interaction_style = "concise"
            actions.append("Configured Echo & Moki for concise, professional responses")
        elif c_val == "warm_balanced":
            prefs.echo.tone = "warm"
            prefs.echo.response_length = "balanced"
            prefs.echo.formality = "neutral"
            prefs.moki.interaction_style = "conversational"
            actions.append("Configured Echo & Moki for warm, balanced responses")
        elif c_val == "casual_brief":
            prefs.echo.tone = "casual"
            prefs.echo.response_length = "concise"
            prefs.echo.formality = "casual"
            prefs.moki.interaction_style = "concise"
            actions.append("Configured Echo & Moki for casual, brief responses")
        elif c_val == "detailed_executive":
            prefs.echo.tone = "executive"
            prefs.echo.response_length = "detailed"
            prefs.echo.formality = "formal"
            prefs.moki.interaction_style = "structured"
            actions.append("Configured Echo & Moki for detailed, structured responses")

    if "schedule_window" in answers:
        w_val = answers["schedule_window"].answer
        if isinstance(w_val, str) and w_val in _WINDOW_PRESETS:
            prefs.sunny.work_start, prefs.sunny.work_end = _WINDOW_PRESETS[w_val]
            actions.append(
                f"Configured Sunny planning window to {prefs.sunny.work_start}–{prefs.sunny.work_end}"
            )
        elif isinstance(w_val, dict) and "start" in w_val and "end" in w_val:
            prefs.sunny.work_start = str(w_val["start"])
            prefs.sunny.work_end = str(w_val["end"])
            actions.append(
                f"Configured Sunny planning window to {prefs.sunny.work_start}–{prefs.sunny.work_end}"
            )

    if "proactive_and_integrations" in answers and isinstance(
        answers["proactive_and_integrations"].answer, list
    ):
        selected = set(str(x) for x in answers["proactive_and_integrations"].answer)
        if "keep_manual" in selected:
            prefs.moki.proactive_suggestions = False
            perms.proactive_suggestions_approved = False
            actions.append("Kept suggestions manual with external access disabled")
        else:
            if "proactive_suggestions" in selected:
                prefs.moki.proactive_suggestions = True
                perms.proactive_suggestions_approved = True
                actions.append("Enabled proactive workload suggestions in Moki")
            if "calendar_interest" in selected:
                perms.google_calendar_interest = True
                if primary_focus == "studies":
                    perms.academic_calendar_interest = True
                actions.append("Noted Calendar integration readiness (external access remains inactive)")
            if "gmail_interest" in selected:
                perms.gmail_notifications_interest = True
                actions.append("Noted Gmail notification readiness (external access remains inactive)")
        perms.external_data_access_active = False

    prefs.pip.task_categories = _dedupe_str_list(prefs.pip.task_categories)
    prefs.scout.research_interests = _dedupe_str_list(prefs.scout.research_interests)
    prefs.moki.main_goals = _dedupe_str_list(prefs.moki.main_goals)
    prefs.sunny.protected_routine_notes = _dedupe_str_list(prefs.sunny.protected_routine_notes)

    updated_state = profile.onboarding_state.model_copy(
        update={"last_actions": actions[-4:]}
    )
    updated_profile = profile.model_copy(
        update={
            "primary_focus": primary_focus,
            "role_or_context": role_or_context,
            "agent_preferences": prefs,
            "integration_permissions": perms,
            "onboarding_state": updated_state,
        }
    )
    return updated_profile, actions


class OnboardingEngine:
    """Service coordinating adaptive onboarding questions, validation, and profile persistence."""

    def __init__(
        self,
        *,
        profile_store: ProfileStore,
        ai_provider: AIProviderService | None = None,
    ) -> None:
        self._store = profile_store
        self._ai = ai_provider

    def _build_response(
        self,
        profile: UserProfileRecord,
        applied_actions: list[str] | None = None,
    ) -> OnboardingStepResponse:
        state = profile.onboarding_state
        qid = state.current_question_id
        question = (
            _build_question_for_context(qid, profile)
            if qid is not None and qid in _BASE_QUESTIONS and profile.onboarding_status in ("not_started", "in_progress")
            else None
        )
        answered_count = len(state.answered_questions) + len(state.skipped_questions)
        estimated_total = max(_estimate_total_questions(state.answers), answered_count + (1 if question else 0), 1)
        percent = (
            100
            if profile.onboarding_status == "completed"
            else min(95, int((answered_count / estimated_total) * 100))
        )
        return OnboardingStepResponse(
            profile=profile,
            current_question=question,
            progress=OnboardingProgress(
                answered_count=answered_count,
                estimated_total=estimated_total,
                percent=percent,
                can_go_back=len(state.history_stack) > 0 and profile.onboarding_status in ("not_started", "in_progress"),
            ),
            applied_actions=applied_actions if applied_actions is not None else state.last_actions,
        )

    async def _maybe_interpret_with_ai(
        self,
        question: QuestionDefinition,
        raw_answer: Any,
    ) -> tuple[Any, str | None]:
        try:
            return _deterministic_interpret(question, raw_answer)
        except ValueError as det_exc:
            if (
                self._ai is None
                or not self._ai.is_configured()
                or not isinstance(raw_answer, str)
                or not question.available_options
            ):
                raise det_exc

            options_payload = [
                {"id": opt.id, "label": opt.label, "description": opt.description}
                for opt in question.available_options
            ]
            system_prompt = (
                "Map the user's onboarding answer strictly to one or more allowed option IDs from the provided list. "
                "Return JSON only: {\"mapped\": <string or list of strings>, \"summary\": \"short explanation\"}. "
                "Never invent option IDs or backend actions."
            )
            user_prompt = (
                f"Question: {question.question_text}\n"
                f"Answer type: {question.answer_type}\n"
                f"Allowed options: {json.dumps(options_payload)}\n"
                f"User reply: {raw_answer}"
            )
            try:
                ai_res = await self._ai.generate_text(
                    system_prompt=system_prompt,
                    user_prompt=user_prompt,
                    temperature=0.0,
                )
                cleaned = ai_res.text.strip()
                start_idx = cleaned.find("{")
                end_idx = cleaned.rfind("}")
                if start_idx != -1 and end_idx > start_idx:
                    parsed = json.loads(cleaned[start_idx : end_idx + 1])
                    mapped = parsed.get("mapped")
                    summary = parsed.get("summary")
                    normalized, _ = _deterministic_interpret(question, mapped)
                    return normalized, str(summary) if summary else None
            except (AIProviderError, ValueError, KeyError, json.JSONDecodeError) as exc:
                logger.debug("AI onboarding interpretation fallback failed: %s", type(exc).__name__)
            raise det_exc

    async def get_state(self, user_id: str) -> OnboardingStepResponse:
        profile = await self._store.get_or_create_profile(user_id)
        return self._build_response(profile)

    async def submit_answer(
        self,
        user_id: str,
        *,
        question_id: str | None,
        answer: Any,
    ) -> OnboardingStepResponse:
        profile = await self._store.get_or_create_profile(user_id)
        state = profile.onboarding_state
        target_qid = question_id or state.current_question_id
        if not target_qid or target_qid not in _BASE_QUESTIONS:
            raise ValueError("No active onboarding question to answer.")
        if state.current_question_id and target_qid != state.current_question_id:
            raise ValueError(
                f"Expected answer for '{state.current_question_id}', received '{target_qid}'."
            )

        question = _build_question_for_context(target_qid, profile)
        normalized_answer, summary = await self._maybe_interpret_with_ai(question, answer)

        next_answers = dict(state.answers)
        # If editing focus back and changing direction, prune answers from obsolete branches.
        if target_qid == "focus" and "focus" in next_answers and next_answers["focus"].answer != normalized_answer:
            next_answers = {}

        now = datetime.now(UTC)
        next_answers[target_qid] = OnboardingAnswerRecord(
            question_id=target_qid,
            answer=normalized_answer,
            interpreted_summary=summary,
            applied_actions=[],
            answered_at=now,
        )

        answered_list = [q for q in state.answered_questions if q != target_qid]
        answered_list.append(target_qid)
        skipped_list = [q for q in state.skipped_questions if q != target_qid]
        history = [q for q in state.history_stack if q != target_qid]
        history.append(target_qid)

        next_qid = _compute_next_question_id(target_qid, next_answers, set(skipped_list))

        next_state = OnboardingState(
            current_question_id=next_qid,
            answered_questions=answered_list,
            skipped_questions=skipped_list,
            history_stack=history,
            answers=next_answers,
            last_actions=[],
        )

        draft_profile = profile.model_copy(
            update={
                "onboarding_status": "completed" if next_qid is None else "in_progress",
                "onboarding_state": next_state,
                "completed_at": now if next_qid is None else None,
            }
        )
        recomputed, all_actions = _recompute_profile_from_answers(draft_profile)
        newest_actions = all_actions[-3:] if all_actions else []
        recomputed.onboarding_state.answers[target_qid].applied_actions = newest_actions
        recomputed.onboarding_state.last_actions = newest_actions

        saved = await self._store.save_profile(recomputed)
        return self._build_response(saved, applied_actions=newest_actions)

    async def go_back(self, user_id: str) -> OnboardingStepResponse:
        profile = await self._store.get_or_create_profile(user_id)
        state = profile.onboarding_state
        if not state.history_stack:
            raise ValueError("Already at the first onboarding question.")

        history = list(state.history_stack)
        previous_qid = history.pop()

        next_state = state.model_copy(
            update={
                "current_question_id": previous_qid,
                "history_stack": history,
            }
        )
        updated = profile.model_copy(
            update={
                "onboarding_status": "in_progress",
                "onboarding_state": next_state,
                "completed_at": None,
            }
        )
        saved = await self._store.save_profile(updated)
        return self._build_response(saved, applied_actions=[])

    async def skip(
        self,
        user_id: str,
        *,
        skip_all: bool = False,
    ) -> OnboardingStepResponse:
        profile = await self._store.get_or_create_profile(user_id)
        state = profile.onboarding_state

        if skip_all:
            next_state = state.model_copy(
                update={
                    "last_actions": ["Paused onboarding; you can resume anytime from your profile."],
                }
            )
            updated = profile.model_copy(
                update={
                    "onboarding_status": "skipped",
                    "onboarding_state": next_state,
                }
            )
            saved = await self._store.save_profile(updated)
            return self._build_response(saved)

        target_qid = state.current_question_id
        if not target_qid or target_qid not in _BASE_QUESTIONS:
            raise ValueError("No active onboarding question to skip.")
        question = _BASE_QUESTIONS[target_qid]
        if not question.skip_allowed:
            raise ValueError("This step is required to route your setup; you can skip the rest of setup instead.")

        skipped_list = [q for q in state.skipped_questions if q != target_qid]
        skipped_list.append(target_qid)
        history = [q for q in state.history_stack if q != target_qid]
        history.append(target_qid)

        next_qid = _compute_next_question_id(target_qid, state.answers, set(skipped_list))
        now = datetime.now(UTC)
        next_state = state.model_copy(
            update={
                "current_question_id": next_qid,
                "skipped_questions": skipped_list,
                "history_stack": history,
                "last_actions": [f"Skipped '{target_qid}'."],
            }
        )
        updated = profile.model_copy(
            update={
                "onboarding_status": "completed" if next_qid is None else "in_progress",
                "onboarding_state": next_state,
                "completed_at": now if next_qid is None else None,
            }
        )
        saved = await self._store.save_profile(updated)
        return self._build_response(saved)

    async def restart(self, user_id: str) -> OnboardingStepResponse:
        profile = await self._store.get_or_create_profile(user_id)
        reset_profile = profile.model_copy(
            update={
                "onboarding_status": "in_progress",
                "onboarding_state": OnboardingState(current_question_id="focus"),
                "completed_at": None,
            }
        )
        saved = await self._store.save_profile(reset_profile)
        return self._build_response(saved, applied_actions=["Restarted adaptive onboarding."])

    async def resume(self, user_id: str) -> OnboardingStepResponse:
        profile = await self._store.get_or_create_profile(user_id)
        state = profile.onboarding_state
        resume_qid = state.current_question_id
        if not resume_qid or resume_qid not in _BASE_QUESTIONS:
            if state.history_stack:
                last_qid = state.history_stack[-1]
                resume_qid = _compute_next_question_id(
                    last_qid,
                    state.answers,
                    set(state.skipped_questions),
                ) or "focus"
            else:
                resume_qid = "focus"
        updated = profile.model_copy(
            update={
                "onboarding_status": "in_progress",
                "onboarding_state": state.model_copy(
                    update={"current_question_id": resume_qid}
                ),
                "completed_at": None,
            }
        )
        saved = await self._store.save_profile(updated)
        return self._build_response(saved)
