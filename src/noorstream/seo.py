"""Deterministic Bengali video metadata. Generated wording must derive only from supplied facts."""
from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Callable, Sequence


class MetadataError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class BengaliMetadata:
    title: str
    description: str
    tags: tuple[str, ...]


_BENGALI = re.compile(r"[\u0980-\u09ff]")


def validate_metadata(metadata: BengaliMetadata, *, title_max: int = 100,
                      description_max: int = 5000, tag_max: int = 30) -> BengaliMetadata:
    errors: list[str] = []
    if not isinstance(metadata.title, str) or not metadata.title.strip():
        errors.append("title must not be empty")
    elif len(metadata.title) > title_max:
        errors.append(f"title exceeds {title_max} characters")
    elif not _BENGALI.search(metadata.title):
        errors.append("title must contain Bengali text")
    if not isinstance(metadata.description, str) or not metadata.description.strip():
        errors.append("description must not be empty")
    elif len(metadata.description) > description_max:
        errors.append(f"description exceeds {description_max} characters")
    elif not _BENGALI.search(metadata.description):
        errors.append("description must contain Bengali text")
    if not isinstance(metadata.tags, tuple) or not metadata.tags:
        errors.append("tags must be a non-empty tuple")
    elif any(not isinstance(tag, str) or not tag.strip() for tag in metadata.tags):
        errors.append("tags must not contain empty values")
    elif len(metadata.tags) > tag_max:
        errors.append(f"at most {tag_max} tags are allowed")
    if errors:
        raise MetadataError("Invalid Bengali metadata: " + "; ".join(errors))
    return metadata


def build_metadata(title: str, description: str, tags: Sequence[str], *,
                   generator: Callable[[str], str] | None = None,
                   source_facts: Sequence[str] = ()) -> BengaliMetadata:
    """Create metadata from supplied facts; optional generator only paraphrases a constrained prompt.

    No generated facts, citations, or direct quotations are accepted as input to this function.
    The deterministic path is preferred. Callers should review generated text against sources.
    """
    if generator is not None:
        if not source_facts or any(not fact.strip() for fact in source_facts):
            raise MetadataError("source facts are required when using a text generator")
        prompt = ("Write only concise Bengali metadata based on these supplied facts. Do not add facts, "
                  "citations, or quotations. Facts: " + " | ".join(source_facts) +
                  f". Proposed title: {title}. Proposed description: {description}.")
        description = generator(prompt)
    return validate_metadata(BengaliMetadata(title.strip(), description.strip(),
                                               tuple(tag.strip() for tag in tags)))
