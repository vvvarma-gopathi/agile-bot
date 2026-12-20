"""Data shapes for AI project plans."""
from typing import Optional

from pydantic import BaseModel, Field


# ---- what the user tells April -------------------------------------------------------
class StoryInput(BaseModel):
    title: str
    description: str = ""
    acceptance_criteria: str = ""


class PlanRequest(BaseModel):
    existing_project_id: Optional[str] = None      # set => add the plan to this project
    project_name: str = ""
    description: str = ""
    goal: str = ""
    status: str = "planning"
    start_date: str = ""                            # ISO yyyy-mm-dd
    end_date: str = ""
    sprint_length_weeks: int = 2
    team_size: int = 0
    velocity_points: int = 0                        # story points per sprint, 0 = spread evenly
    stories: list[StoryInput] = Field(default_factory=list)
    notes: str = ""


# ---- what Gemini returns (kept constraint-free: structured-output friendly) -------------
class LLMTask(BaseModel):
    title: str
    description: str
    priority: str
    estimated_hours: float


class LLMStory(BaseModel):
    title: str
    description: str
    acceptance_criteria: str
    priority: str
    story_points: int
    tasks: list[LLMTask]


class LLMEpic(BaseModel):
    title: str
    description: str
    priority: str
    stories: list[LLMStory]


class LLMPlan(BaseModel):
    epics: list[LLMEpic]
