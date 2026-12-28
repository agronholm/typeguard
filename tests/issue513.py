from typing import Annotated

from typeguard import typechecked

annotation_map = {"a b": int, "int": int, "label": int}
# Using this global instead of the literal key would select the wrong type.
label = "other"
annotation_map[label] = str
pair_map = {("int", "label"): int}
MyAnnotated = Annotated


@typechecked
def annotated_by_string_key(x: annotation_map["a b"]) -> int:
    return x


@typechecked
def aliased_annotated(x: MyAnnotated[int, "a b"]) -> int:
    return x


@typechecked
def annotated_by_identifier(x: annotation_map["label"]) -> int:
    return x


@typechecked
def annotated_by_builtin_name(x: annotation_map["int"]) -> int:
    return x


@typechecked
def aliased_annotated_identifier(x: MyAnnotated[int, "label"]) -> int:
    return x


@typechecked
def ordinary_forward_reference(x: list["int"]) -> None:
    pass


@typechecked
def annotated_by_pair(x: pair_map["int", "label"]) -> int:
    return x
