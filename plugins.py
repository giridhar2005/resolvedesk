"""Small, explicit extension contracts for ResolveDesk adapters.

Plugins are Python objects supplied by the application owner. ResolveDesk does
not discover or import arbitrary files from disk.
"""

import re
from typing import Protocol


PLUGIN_KINDS = ("classifier", "knowledge", "destination")


class ClassifierPlugin(Protocol):
    name: str
    version: str
    description: str

    def classify(self, ticket_text: str) -> dict: ...


class KnowledgePlugin(Protocol):
    name: str
    version: str
    description: str

    def retrieve(self, ticket_text: str, category: str, knowledge_base: list[dict]) -> list[dict]: ...


class DestinationPlugin(Protocol):
    name: str
    version: str
    description: str

    def write(self, work, entry: dict) -> None: ...


class PluginRegistry:
    """Holds one trusted implementation for each replaceable workflow step."""

    def __init__(self, classifier, knowledge, destination):
        self._plugins = {
            "classifier": self._validate("classifier", classifier, "classify"),
            "knowledge": self._validate("knowledge", knowledge, "retrieve"),
            "destination": self._validate("destination", destination, "write"),
        }

    @staticmethod
    def _validate(kind, plugin, method):
        name = getattr(plugin, "name", None)
        version = getattr(plugin, "version", None)
        description = getattr(plugin, "description", None)
        if not isinstance(name, str) or not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}", name):
            raise ValueError(f"The {kind} plugin needs a lowercase identifier in its name attribute.")
        if not isinstance(version, str) or not version.strip():
            raise ValueError(f"The {kind} plugin needs a non-empty version attribute.")
        if not isinstance(description, str) or not description.strip():
            raise ValueError(f"The {kind} plugin needs a short description attribute.")
        if not callable(getattr(plugin, method, None)):
            raise ValueError(f"The {kind} plugin must implement {method}().")
        return plugin

    @property
    def classifier(self):
        return self._plugins["classifier"]

    @property
    def knowledge(self):
        return self._plugins["knowledge"]

    @property
    def destination(self):
        return self._plugins["destination"]

    def describe(self):
        return [
            {"kind": kind, "name": plugin.name, "version": plugin.version, "description": plugin.description}
            for kind, plugin in self._plugins.items()
        ]
