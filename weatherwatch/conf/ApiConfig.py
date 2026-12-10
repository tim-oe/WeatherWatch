from util.Logger import logger

__all__ = ["ApiConfig"]


@logger
class ApiConfig:
    """
    status API config data
    """

    HOST_KEY = "host"
    PORT_KEY = "port"
    TOKEN_KEY = "token"

    def __init__(self, config: dict):
        """
        ctor
        :param self: this
        :param config: the api config mapping
        """
        for key in config:
            self.__dict__[key] = config[key]

    @property
    def host(self) -> str:
        """
        host property getter
        :param self: this
        :return: the listen host
        """
        return self.__dict__[ApiConfig.HOST_KEY]

    @property
    def port(self) -> int:
        """
        port property getter
        :param self: this
        :return: the listen port
        """
        return self.__dict__[ApiConfig.PORT_KEY]

    @property
    def token(self) -> str:
        """
        token property getter
        :param self: this
        :return: the bearer token, or empty when unset
        """
        value = self.__dict__.get(ApiConfig.TOKEN_KEY)
        if value is None:
            return ""
        return str(value)
