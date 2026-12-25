"""The errors of :class:`~setuav_studio.api.StudioAPI`."""


class ProjectLockedError(RuntimeError):
    """The project takes no edits: a script runs, or it is open read-only."""


class NameTakenError(ValueError):
    """A name another item of the project already has."""
