"""Approved REST extension example; no automatic Story Python execution."""
def configure(extension):
    @extension.get('/hello', summary='Return a sample greeting',
                   response_schema={'type':'object','properties':{'message':{'type':'string'}}})
    def hello(payload):
        return {'message':'Welcome to the Lobby!'}


def example(api):
    """Optional registration from an already trusted host."""
    extension = api.extension('lobby')
    configure(extension)
    api.register(extension)
    return extension
