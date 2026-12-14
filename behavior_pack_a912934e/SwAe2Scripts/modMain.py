# -*- coding: utf-8 -*-
from mod.common.mod import Mod
import mod.client.extraClientApi as clientApi
import mod.server.extraServerApi as serverApi

from SwAe2Scripts.common import config


@Mod.Binding(name=config.mod_name, version=config.mod_version)
class SwAe2Mod(object):

    def __init__(self):
        pass

    @Mod.InitServer()
    def initServer(self):
        serverApi.RegisterSystem(config.mod_name, config.server_system_name, config.server_class_path)

    @Mod.InitClient()
    def initClient(self):
        clientApi.RegisterSystem(config.mod_name, config.client_system_name, config.client_class_path)
