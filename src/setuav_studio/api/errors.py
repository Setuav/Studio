"""The errors of :class:`~setuav_studio.api.StudioAPI`."""


class ProjectLockedError(RuntimeError):
    """The project is not edited while a script runs."""


class NameTakenError(ValueError):
    """A name another item of the project already has."""
