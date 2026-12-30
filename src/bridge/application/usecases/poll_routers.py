import logging

from bridge.domain.execeptions.router_error import RouterAuthenticationError, RouterError


class PollRouters:
    def __init__(self, repository, gateway, publisher):
        self.repository = repository
        self.gateway = gateway
        self.publisher = publisher
        self._authentication_failed = set()

    def suspend_authentication(self, router_id: str) -> None:
        self._authentication_failed.add(router_id)

    def execute(self):
        results = []
        for router in self.repository.list_all():
            reachable = self.gateway.is_reachable(router)
            if not reachable:
                self._authentication_failed.discard(router.id)
                self.publisher.unavailable(router, reachable=False)
                results.append(False)
                continue
            if router.id in self._authentication_failed:
                self.publisher.unavailable(router, reachable=True)
                results.append(False)
                continue
            try:
                metric, devices = self.gateway.collect(router)
            except RouterAuthenticationError as error:
                logging.getLogger(__name__).warning("%s: %s; novas tentativas suspensas.", router.model, error)
                self._authentication_failed.add(router.id)
                self.publisher.unavailable(router, reachable=True)
                results.append(False)
                continue
            except (RouterError, ValueError, TypeError, KeyError) as error:
                logging.getLogger(__name__).warning("%s: coleta falhou (%s).", router.model, type(error).__name__)
                self.publisher.unavailable(router, reachable=True)
                results.append(False)
                continue
            self.publisher.publish(router, metric, devices)
            results.append(True)
        return tuple(results)
