"""Reads the standing prompt files from ``config/prompts/`` (``Settings.prompts_dir``).

A service never reads a file, so whoever builds the writer (S34) loads the policy here and passes the text
to ``domain.prompting.assemble``, which cleans it of comments.
"""

from pathlib import Path

from gtm_studio.domain.errors import InvalidInputError

WRITER_POLICY_FILE = "writer_policy.md"


class PromptFileError(InvalidInputError):
    """A prompt file is missing, unreadable or empty. ``detail`` names the file, never its content."""


def load_writer_policy(prompts_dir: Path) -> str:
    """The writer's standing instructions: the text of ``writer_policy.md``."""
    path = prompts_dir / WRITER_POLICY_FILE
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise PromptFileError(f"{WRITER_POLICY_FILE} not found in {prompts_dir}") from None
    except (OSError, UnicodeDecodeError) as exc:
        raise PromptFileError(f"{WRITER_POLICY_FILE} can't be read ({type(exc).__name__})") from exc
    if not text.strip():
        raise PromptFileError(f"{WRITER_POLICY_FILE} is empty")
    return text
