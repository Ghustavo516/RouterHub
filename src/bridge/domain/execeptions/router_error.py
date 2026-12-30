class RouterError(Exception):
    """Erro de comunicação ou operação com o roteador."""


class RouterConnectionError(RouterError):
    """Não foi possível conectar ao roteador."""


class RouterAuthenticationError(RouterError):
    """O roteador recusou a autenticação."""


class RouterProtocolError(RouterError):
    """O roteador retornou uma resposta inválida ou incompatível."""


class RouterCapabilityError(RouterError):
    """O roteador não suporta a funcionalidade solicitada."""
