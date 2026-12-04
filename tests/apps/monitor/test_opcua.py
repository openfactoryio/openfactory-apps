""" Unit tests for the OpenFactory Monitor OPC UA probe server. """

import asyncio
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import AsyncMock, MagicMock, Mock, call, patch
from apps.monitor.src import opcua


class TestOPCUAServer(TestCase):
    """ Tests for OPC UA server configuration and diagnostic callbacks. """

    def setUp(self):
        self.logger = Mock()
        self.mock_server = self.enterContext(patch.object(opcua, "Server"))

    def test_default_configuration(self):
        """ Test the default OPC UA endpoint. """
        server = opcua.OPCUAServer(self.logger)

        self.assertIs(server.logger, self.logger)
        self.assertEqual(server.opcua_endpoint, "opc.tcp://0.0.0.0:4840")
        self.mock_server.assert_called_once_with()
        self.assertIs(server.server, self.mock_server.return_value)
        self.assertIsNone(server.probe)

    def test_custom_configuration(self):
        """ Test a custom OPC UA endpoint. """
        endpoint = "opc.tcp://127.0.0.1:4841"
        server = opcua.OPCUAServer(self.logger, opcua_endpoint=endpoint)

        self.assertEqual(server.opcua_endpoint, endpoint)
        self.mock_server.assert_called_once_with()
        self.assertIs(server.server, self.mock_server.return_value)
        self.assertIsNone(server.probe)

    def _assert_subscription_logging(self, callback_name, operation):
        """ Verify that the callback logs the monitored item information. """
        server = opcua.OPCUAServer(self.logger)
        event = SimpleNamespace(
            is_external=True,
            request_params={"request": "probe"},
            response_params={"response": "probe"},
        )

        getattr(server, callback_name)(event, None)

        self.logger.debug.assert_called_once_with(
            f"[OPC UA Probe] Monitored item {operation} "
            "(external=%s)\n"
            "    request=%r\n"
            "    response=%r",
            event.is_external,
            event.request_params,
            event.response_params,
        )

    def test_on_subscription_created(self):
        """ Test diagnostics for creation of monitored items. """
        self._assert_subscription_logging("on_subscription_created", "created")

    def test_on_subscription_deleted(self):
        """ Test diagnostics for deletion of monitored items. """
        self._assert_subscription_logging("on_subscription_deleted", "deleted")

    def test_on_subscription_modified(self):
        """ Test diagnostics for modification of monitored items. """
        self._assert_subscription_logging("on_subscription_modified", "modified")


class TestOPCUAServerExecution(IsolatedAsyncioTestCase):
    """ Tests for asynchronous OPC UA probe server execution. """

    async def test_start(self):
        """
        Test server initialization, probe updates and cancellation.

        Address space (namespace index 2):
            Objects
              +-- ProbeObject
                    +-- Probe (String)

        Timestamp sequence:
            00:00:00  Initial variable value
            00:00:01  First write, sleep(1)
            00:00:02  Second write, sleep(1), cancellation
        """
        logger = Mock()
        mock_server = MagicMock()
        mock_server.init = AsyncMock()
        mock_server.register_namespace = AsyncMock(return_value=2)
        mock_server.__aenter__ = AsyncMock(return_value=mock_server)
        mock_server.__aexit__ = AsyncMock(return_value=False)

        probe = Mock(write_value=AsyncMock())
        probe_object = Mock(add_variable=AsyncMock(return_value=probe))
        mock_server.nodes.objects.add_object = AsyncMock(return_value=probe_object)

        timestamps = [
            "2026-01-01T00:00:00Z",
            "2026-01-01T00:00:01Z",
            "2026-01-01T00:00:02Z",
        ]
        sleep = AsyncMock(side_effect=[None, asyncio.CancelledError()])
        # Patch only the module binding, leaving the event loop's sleep intact.
        with patch.object(opcua, "Server", return_value=mock_server), \
                patch.object(opcua, "current_timestamp", side_effect=timestamps) as timestamp, \
                patch.object(opcua, "asyncio", SimpleNamespace(sleep=sleep)):
            server = opcua.OPCUAServer(logger, opcua_endpoint="opc.tcp://127.0.0.1:4841")
            with self.assertRaises(asyncio.CancelledError):
                await server.start()

        mock_server.init.assert_awaited_once_with()
        self.assertEqual(mock_server.subscribe_server_callback.call_args_list, [
            call(opcua.CallbackType.ItemSubscriptionCreated, server.on_subscription_created),
            call(opcua.CallbackType.ItemSubscriptionDeleted, server.on_subscription_deleted),
            call(opcua.CallbackType.ItemSubscriptionModified, server.on_subscription_modified),
        ])
        mock_server.set_endpoint.assert_called_once_with("opc.tcp://127.0.0.1:4841")
        mock_server.set_server_name.assert_called_once_with("OpenFactory OPC UA Server")
        mock_server.register_namespace.assert_awaited_once_with("http://openfactory")
        mock_server.nodes.objects.add_object.assert_awaited_once_with(2, "ProbeObject")
        probe_object.add_variable.assert_awaited_once_with(2, "Probe", timestamps[0])
        self.assertIs(server.probe, probe)
        self.assertEqual(timestamp.call_count, 3)
        self.assertEqual(probe.write_value.await_args_list, [call(ts) for ts in timestamps[1:]])
        self.assertEqual(sleep.await_args_list, [call(1), call(1)])

        mock_server.__aenter__.assert_awaited_once_with()
        mock_server.__aexit__.assert_awaited_once()
        self.assertIs(mock_server.__aexit__.await_args.args[0], asyncio.CancelledError)
        logger.info.assert_any_call("[OPC UA Probe] OpenFactory OPC UA Server stopping")
