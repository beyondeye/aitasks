class QuestionError(ValueError):
    """Invalid or unsupported question input; never an implicit answer."""


class OtherTextMissing(QuestionError):
    """A form chose Other but sent no answer text: Other stays requested, never answered."""


class ReplyRefused(QuestionError):
    """A multi-select reply the user can correct. Its text is one short sentence
    for the user; nothing was recorded and the question stays open."""
