class Router(object):
    def __init__(self): self.handlers={}
    def register(self,key,handler):
        if key in self.handlers or not callable(handler): raise ValueError('Invalid or duplicate command')
        self.handlers[key]=handler
    def run(self,key,context):
        if key not in self.handlers: raise ValueError('Unknown command: '+key)
        return self.handlers[key](context)
