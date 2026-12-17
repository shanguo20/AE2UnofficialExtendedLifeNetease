# -*- coding: utf-8 -*-
from mod.common.mod import Mod
import mod.client.extraClientApi as clientApi
import mod.server.extraServerApi as serverApi

from SwAe2Scripts.Common import Config


@Mod.Binding(name=Config.mod_name, version=Config.mod_version)
class SwMod(object):

    def __init__(self):
        pass

    @Mod.InitServer()
    def initServer(self):
        serverApi.RegisterComponent(Config.mod_name, Config.network_component_name,
                                    Config.network_component_class_path)
        serverApi.RegisterComponent(Config.mod_name, Config.storage_component_name,
                                    Config.storage_component_class_path)
        serverApi.RegisterSystem(Config.mod_name, Config.server_system_name, Config.server_class_path)

    @Mod.InitClient()
    def initClient(self):
        clientApi.RegisterSystem(Config.mod_name, Config.client_system_name, Config.client_class_path)
