import os
class ResourceManager(object):
    def __init__(self,root): self.root=os.path.realpath(root)
    def file(self,relative):
        if os.path.isabs(relative): raise ValueError('Relative resource path required')
        target=os.path.realpath(os.path.join(self.root,relative))
        if not os.path.normcase(target).startswith(os.path.normcase(self.root+os.sep)): raise ValueError('Resource outside root')
        if not os.path.isfile(target): raise IOError('Missing resource: '+relative)
        return target
