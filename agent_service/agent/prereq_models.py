from typing import List, Literal, Union

from pydantic import BaseModel, Field


class CourseOption(BaseModel):
    type: Literal["COURSE"] = "COURSE"
    course: str = Field(description="The course code matching e.g. CSE 101 or CHEM 4BL")


class OtherOption(BaseModel):
    type: Literal["OTHER"] = "OTHER"
    description: str = Field(
        description="Non-course prerequisite fulfiller (e.g., MPE score, AP exam, instructor consent)"
    )


class OrGroup(BaseModel):
    type: Literal["OR"] = "OR"
    options: List[Union[CourseOption, OtherOption, "AndGroup", "OrGroup"]]


class AndGroup(BaseModel):
    type: Literal["AND"] = "AND"
    courses: List[Union[str, CourseOption, OtherOption, OrGroup, "AndGroup"]]


class Prerequisite(BaseModel):
    root_group: Union[AndGroup, OrGroup, CourseOption, OtherOption]


OrGroup.model_rebuild()
AndGroup.model_rebuild()
