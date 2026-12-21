"""Project storage: VFD archives in a workspace directory.

Project ids double as file names, so they are strictly validated to prevent
path traversal. Validation errors (422) and storage errors (500) are separate
types so the API can map them without guessing.
"""
