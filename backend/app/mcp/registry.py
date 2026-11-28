"""Closed MCP tool registry.

Unknown names are absent. Mutation and SQL names are rejected at construction
so a later edit cannot register them by accident without failing startup.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import TypeVar, cast

from pydantic import BaseModel

from app.mcp.handlers import (
    McpHandlerContext,
    handle_get_clinical_document,
    handle_get_encounter,
    handle_get_encounter_records,
    handle_get_patient,
    handle_get_patient_appointments,
    handle_search_patient_encounters,
)
from app.mcp.profiles import (
    MUTATION_TOOL_NAMES,
    PROFILE_TOOLS,
    SQL_TOOL_NAMES,
    TOOL_DESCRIPTIONS,
    McpCapabilityProfile,
    McpToolName,
)
from app.mcp.schemas import (
    ClinicalDocumentToolResult,
    EncounterRecordsToolResult,
    EncounterSearchResult,
    GetClinicalDocumentInput,
    GetEncounterInput,
    GetEncounterRecordsInput,
    GetEncounterResult,
    GetPatientAppointmentsInput,
    GetPatientInput,
    PatientAppointmentsToolResult,
    PatientToolResult,
    SearchPatientEncountersInput,
)

_TOOL_NAME = re.compile(r"^[a-z][a-z0-9_]{0,63}$")
_FORBIDDEN = MUTATION_TOOL_NAMES | SQL_TOOL_NAMES

ToolHandler = Callable[[McpHandlerContext, BaseModel], BaseModel]
_InputT = TypeVar("_InputT", bound=BaseModel)
_OutputT = TypeVar("_OutputT", bound=BaseModel)


@dataclass(frozen=True, slots=True)
class McpToolDefinition:
    name: McpToolName
    description: str
    input_model: type[BaseModel]
    output_model: type[BaseModel]
    profiles: frozenset[McpCapabilityProfile]
    handle: ToolHandler

    @property
    def input_schema(self) -> dict[str, object]:
        return self.input_model.model_json_schema()

    @property
    def output_schema(self) -> dict[str, object]:
        return self.output_model.model_json_schema()


@dataclass(frozen=True, slots=True)
class McpToolDescriptor:
    name: str
    description: str
    input_schema: dict[str, object]
    output_schema: dict[str, object]


class McpToolRegistry:
    def __init__(self, definitions: tuple[McpToolDefinition, ...]) -> None:
        names = [item.name for item in definitions]
        if len(names) != len(set(names)):
            raise ValueError("MCP tool registry contains a duplicate name.")
        registered = {item.name.value for item in definitions}
        if registered & _FORBIDDEN:
            raise ValueError("MCP tool registry contains a forbidden tool.")
        known = frozenset(McpToolName)
        for profile, allowed in PROFILE_TOOLS.items():
            if not allowed <= known:
                raise ValueError(f"Capability profile {profile.value} names an unknown tool.")
            missing = {name for name in allowed if name not in names}
            if missing:
                raise ValueError(
                    f"Capability profile {profile.value} allows a tool that is not registered."
                )
        for item in definitions:
            if not item.profiles:
                raise ValueError(f"Tool {item.name.value} is not on any capability profile.")
            if item.description != TOOL_DESCRIPTIONS[item.name]:
                raise ValueError(f"Tool {item.name.value} description is not the static catalog.")
        self._ordered = definitions
        self._by_name = {item.name.value: item for item in definitions}

    @property
    def names(self) -> frozenset[str]:
        return frozenset(self._by_name)

    def get(self, name: str) -> McpToolDefinition | None:
        if _TOOL_NAME.fullmatch(name) is None:
            return None
        return self._by_name.get(name)

    def visible_to(self, profile: McpCapabilityProfile) -> tuple[McpToolDescriptor, ...]:
        allowed = PROFILE_TOOLS[profile]
        return tuple(
            McpToolDescriptor(
                name=item.name.value,
                description=item.description,
                input_schema=item.input_schema,
                output_schema=item.output_schema,
            )
            for item in self._ordered
            if item.name in allowed
        )


def build_default_registry() -> McpToolRegistry:
    """The only tool set Phase 9 exposes."""

    return McpToolRegistry(
        (
            _definition(
                McpToolName.GET_PATIENT,
                GetPatientInput,
                PatientToolResult,
                handle_get_patient,
            ),
            _definition(
                McpToolName.GET_ENCOUNTER,
                GetEncounterInput,
                GetEncounterResult,
                handle_get_encounter,
            ),
            _definition(
                McpToolName.SEARCH_PATIENT_ENCOUNTERS,
                SearchPatientEncountersInput,
                EncounterSearchResult,
                handle_search_patient_encounters,
            ),
            _definition(
                McpToolName.GET_ENCOUNTER_RECORDS,
                GetEncounterRecordsInput,
                EncounterRecordsToolResult,
                handle_get_encounter_records,
            ),
            _definition(
                McpToolName.GET_CLINICAL_DOCUMENT,
                GetClinicalDocumentInput,
                ClinicalDocumentToolResult,
                handle_get_clinical_document,
            ),
            _definition(
                McpToolName.GET_PATIENT_APPOINTMENTS,
                GetPatientAppointmentsInput,
                PatientAppointmentsToolResult,
                handle_get_patient_appointments,
            ),
        )
    )


def _definition(
    name: McpToolName,
    input_model: type[_InputT],
    output_model: type[_OutputT],
    handle: Callable[[McpHandlerContext, _InputT], _OutputT],
) -> McpToolDefinition:
    profiles = frozenset(profile for profile, allowed in PROFILE_TOOLS.items() if name in allowed)
    return McpToolDefinition(
        name=name,
        description=TOOL_DESCRIPTIONS[name],
        input_model=input_model,
        output_model=output_model,
        profiles=profiles,
        # The gateway validates every payload with this definition's own
        # ``input_model`` before calling ``handle``, so the erased signature holds.
        handle=cast(ToolHandler, handle),
    )
