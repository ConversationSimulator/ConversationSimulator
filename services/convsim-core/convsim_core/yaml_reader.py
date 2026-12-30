# SPDX-License-Identifier: Apache-2.0
"""YAML read with the C parser that comes with PyYAML, about ten times as fast.

On a first launch, and after an update, the engine reads every file of the
official packs before it can answer the app, most of them more than once.

Both parsers give the same data. Where the C one objects, the text is read again
with the Python one, which has the last word: its message shows the line that is
wrong, and that is what the author of a pack needs to see.

Whatever the engine reads out of a pack is read here, so that the scan of a pack
and the conversation played from it can never see two different things.
"""
from __future__ import annotations

from typing import Any, TextIO, Union

import yaml

#: Missing where PyYAML was built without its C part.
_C_LOADER = getattr(yaml, "CSafeLoader", None)


def safe_load(source: Union[str, TextIO]) -> Any:
    """What ``yaml.safe_load`` gives for ``source``, sooner."""
    text = source if isinstance(source, str) else source.read()
    if _C_LOADER is not None:
        try:
            return yaml.load(text, Loader=_C_LOADER)  # plain data only, as SafeLoader
        except (yaml.YAMLError, UnicodeError):
            pass
    return yaml.safe_load(text)
