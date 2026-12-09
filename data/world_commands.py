"""Compatibility import for the owner-staged canonical command translator."""

def translate_java(command, edition):
    from lifecycle.runtime_api import native_module
    return native_module('Bedrock/Commands.py').translate_java(command, edition)


def command_data():
    """Read the same owner-staged grammar and dimension/color catalog."""
    from lifecycle.runtime_api import native_module
    return native_module('Bedrock/Commands.py').command_data()
