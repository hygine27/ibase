"""Enums shared by iBase modules."""

from __future__ import annotations

from enum import StrEnum


class DeploymentSide(StrEnum):
    SOURCE = "source"
    SERVICE = "service"


class RuntimeEnvironment(StrEnum):
    DEV = "dev"
    TEST = "test"
    PROD = "prod"


class AppName(StrEnum):
    IBASE_UPSTREAM = "ibase_upstream"
    IBASE_GATEWAY = "ibase_gateway"
    IBASE_JOB_RUNNER = "ibase_job_runner"
    IBASE_RECONCILE = "ibase_reconcile"
