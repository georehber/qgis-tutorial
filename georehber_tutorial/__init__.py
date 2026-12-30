def classFactory(iface):
    from .plugin import TutorialPlugin
    return TutorialPlugin(iface)
