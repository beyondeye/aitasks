class QuestionError(ValueError):
    """Invalid or unsupported question input; never an implicit answer."""


class OtherTextMissing(QuestionError):
    """A form chose Other but sent no answer text: Other stays requested, never answered."""
