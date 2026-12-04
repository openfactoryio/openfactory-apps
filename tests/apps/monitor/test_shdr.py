""" Unit tests for the OpenFactory Monitor SHDR probe server. """

import asyncio
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import AsyncMock, MagicMock, Mock, call, patch
from apps.monitor.src import shdr


class TestSHDRServer(TestCase):
    """ Tests for SHDR server configuration. """

    def test_default_configuration(self):
        """ Test the default SHDR host and port. """
        logger = Mock()
        server = shdr.SHDRServer(logger)

        self.assertIs(server.logger, logger)
        self.assertEqual(server.host, "0.0.0.0")
        self.assertEqual(server.port, 7878)

    def test_custom_configuration(self):
        """ Test a custom SHDR host and port. """
        logger = Mock()
        server = shdr.SHDRServer(logger, host="127.0.0.1", port=7879)

        self.assertIs(server.logger, logger)
        self.assertEqual(server.host, "127.0.0.1")
        self.assertEqual(server.port, 7879)


class TestSHDRServerExecution(IsolatedAsyncioTestCase):
    """ Tests for asynchronous SHDR server execution and client handling. """

    def setUp(self):
        self.logger = Mock()
        self.server = shdr.SHDRServer(self.logger, host="127.0.0.1", port=7879)
        self.reader = Mock(spec=asyncio.StreamReader)
        self.writer = Mock(spec=asyncio.StreamWriter)
        self.writer.get_extra_info.return_value = ("127.0.0.1", 12345)
        self.writer.drain = AsyncMock()

    async def test_start(self):
        """ Test TCP server initialization and context cleanup on cancellation. """
        mock_server = MagicMock()
        mock_server.serve_forever = AsyncMock(side_effect=asyncio.CancelledError())
        mock_server.__aenter__ = AsyncMock(return_value=mock_server)
        mock_server.__aexit__ = AsyncMock(return_value=False)
        start_server = AsyncMock(return_value=mock_server)

        with patch.object(shdr, "asyncio", SimpleNamespace(start_server=start_server)):
            with self.assertRaises(asyncio.CancelledError):
                await self.server.start()

        start_server.assert_awaited_once_with(self.server.handle_client, "127.0.0.1", 7879)
        mock_server.__aenter__.assert_awaited_once_with()
        mock_server.serve_forever.assert_awaited_once_with()
        mock_server.__aexit__.assert_awaited_once()
        self.assertIs(mock_server.__aexit__.await_args.args[0], asyncio.CancelledError)
        self.logger.info.assert_called_once_with("SHDR server listening on 127.0.0.1:7879")

    async def test_handle_client_periodic_transmission(self):
        """
        Test periodic SHDR observations and connection closure on cancellation.

        Timestamp sequence:
            00:00:00  First observation, drain(), sleep(1)
            00:00:01  Second observation, drain(), sleep(1), cancellation

        Each observation contains the emission timestamp, the probe identifier
        and the timestamp as its value, followed by a newline:
            timestamp|probe|timestamp\\n
        """
        timestamps = ["2026-01-01T00:00:00Z", "2026-01-01T00:00:01Z"]
        sleep = AsyncMock(side_effect=[None, asyncio.CancelledError()])
        # Patch only the module binding, leaving the event loop's sleep intact.
        with patch.object(shdr, "current_timestamp", side_effect=timestamps) as timestamp, \
                patch.object(shdr, "asyncio", SimpleNamespace(sleep=sleep)):
            with self.assertRaises(asyncio.CancelledError):
                await self.server.handle_client(self.reader, self.writer)

        self.writer.get_extra_info.assert_called_once_with("peername")
        self.assertEqual(timestamp.call_count, 2)
        self.assertEqual(self.writer.write.call_args_list, [
            call(b"2026-01-01T00:00:00Z|probe|2026-01-01T00:00:00Z\n"),
            call(b"2026-01-01T00:00:01Z|probe|2026-01-01T00:00:01Z\n"),
        ])
        self.assertEqual(self.writer.drain.await_args_list, [call(), call()])
        self.assertEqual(sleep.await_args_list, [call(1), call(1)])
        self.writer.close.assert_called_once_with()
        self.logger.info.assert_called_once_with("SHDR client connected: ('127.0.0.1', 12345)")

    async def test_handle_client_connection_errors(self):
        """ Test that connection errors during write or drain close the client. """
        for error in (ConnectionResetError, BrokenPipeError, ConnectionAbortedError):
            for operation in ("write", "drain"):
                with self.subTest(error=error.__name__, operation=operation):
                    self.writer.reset_mock(side_effect=True)
                    self.logger.reset_mock()
                    getattr(self.writer, operation).side_effect = error()
                    sleep = AsyncMock(side_effect=AssertionError("Unexpected sleep after disconnection"))
                    with patch.object(shdr, "current_timestamp", return_value="2026-01-01T00:00:00Z"), \
                            patch.object(shdr, "asyncio", SimpleNamespace(sleep=sleep)):
                        await self.server.handle_client(self.reader, self.writer)

                    self.writer.write.assert_called_once_with(
                        b"2026-01-01T00:00:00Z|probe|2026-01-01T00:00:00Z\n"
                    )
                    if operation == "write":
                        self.writer.drain.assert_not_awaited()
                    else:
                        self.writer.drain.assert_awaited_once_with()
                    sleep.assert_not_awaited()
                    self.writer.close.assert_called_once_with()
                    self.assertEqual(self.logger.info.call_args_list, [
                        call("SHDR client connected: ('127.0.0.1', 12345)"),
                        call("SHDR client disconnected: ('127.0.0.1', 12345)"),
                    ])

    async def test_handle_client_unexpected_error(self):
        """ Test that unexpected errors propagate and the client is closed. """
        self.writer.drain.side_effect = RuntimeError("Unexpected error")
        sleep = AsyncMock(side_effect=AssertionError("Unexpected sleep after error"))
        with patch.object(shdr, "current_timestamp", return_value="2026-01-01T00:00:00Z"), \
                patch.object(shdr, "asyncio", SimpleNamespace(sleep=sleep)):
            with self.assertRaisesRegex(RuntimeError, "Unexpected error"):
                await self.server.handle_client(self.reader, self.writer)

        self.writer.drain.assert_awaited_once_with()
        sleep.assert_not_awaited()
        self.writer.close.assert_called_once_with()
        self.logger.info.assert_called_once_with("SHDR client connected: ('127.0.0.1', 12345)")
