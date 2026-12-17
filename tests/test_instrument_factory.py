"""仪器型号识别与连接服务集成测试。"""

import unittest

from autotesting.application.instrument_connection_service import (
    InstrumentConnectionError,
    InstrumentConnectionService,
)
from drivers.agilent_e8251a import AgilentE8251A
from drivers.instrument_factory import SupportedInstrumentDriverFactory
from drivers.keysight_n9020a import KeysightN9020A
from drivers.keysight_n9030a import KeysightN9030A
from drivers.rigol_dp832 import RigolDP832
from drivers.rohde_schwarz_fsv3030 import RohdeSchwarzFSV3030
from drivers.unit_udp3305s_e import UniTUDP3305SE
from tests.test_instrument_drivers import FakeVisaResource


class FakeConnector:
    def __init__(self, resource: FakeVisaResource) -> None:
        self.resource = resource

    def connect(self, _address: str) -> FakeVisaResource:
        return self.resource


class SupportedInstrumentDriverFactoryTest(unittest.TestCase):
    def setUp(self) -> None:
        self.factory = SupportedInstrumentDriverFactory()

    def test_creates_all_supported_model_drivers(self) -> None:
        cases = (
            ("signal_source", "Agilent Technologies,E8251A,US1,A.01", AgilentE8251A),
            ("spectrum_analyzer", "Agilent Technologies,N9020A,MY1,A.02", KeysightN9020A),
            ("spectrum_analyzer", "Agilent Technologies,N9030A,MY1,A.14.54", KeysightN9030A),
            ("spectrum_analyzer", "Rohde&Schwarz,FSV3030,1330.5000K30/100001,2.50", RohdeSchwarzFSV3030),
            ("power_supply", "UNI-T,UDP3305S-E,PS1,1.0", UniTUDP3305SE),
            ("power_supply", "RIGOL TECHNOLOGIES,DP832,DP1,1.0", RigolDP832),
        )
        for role, idn, expected_class in cases:
            with self.subTest(role=role, idn=idn):
                resource = FakeVisaResource({"*IDN?": idn})
                driver = self.factory.create(role, resource)
                self.assertIsInstance(driver, expected_class)
                self.assertEqual(idn, driver.identity.raw)

    def test_selected_connection_role_takes_precedence_over_reported_model(self) -> None:
        resource = FakeVisaResource({"*IDN?": "RIGOL TECHNOLOGIES,DP832,DP1,1.0"})
        driver = self.factory.create("signal_source", resource)
        driver.configure_cw(1.4e9, -40)

        self.assertIsInstance(driver, AgilentE8251A)
        self.assertEqual("DP832", driver.identity.model)
        self.assertIn("SOUR:FREQ:CW 1400000000 HZ", resource.writes)

    def test_uses_role_compatible_driver_for_unknown_models(self) -> None:
        cases = (
            ("signal_source", "OTHER,SG-1000,1,1", AgilentE8251A),
            ("spectrum_analyzer", "OTHER,SA-1000,1,1", KeysightN9020A),
            ("spectrum_analyzer", "Rohde & Schwarz,FSW26,1,1", RohdeSchwarzFSV3030),
            ("spectrum_analyzer", "R&S,FSV-30,1,1", RohdeSchwarzFSV3030),
            ("spectrum_analyzer", "RS,FSV3050,1,1", RohdeSchwarzFSV3030),
            ("spectrum_analyzer", "ROHDE & SCHWARZ GmbH & Co. KG,UNKNOWN,1,1", RohdeSchwarzFSV3030),
            ("power_supply", "OTHER,PS-1000,1,1", RigolDP832),
            ("power_supply", "RIGOL TECHNOLOGIES,DP999,1,1", RigolDP832),
            ("power_supply", "UNI-T,UDP9999,1,1", UniTUDP3305SE),
        )
        for role, idn, expected_class in cases:
            with self.subTest(role=role, idn=idn):
                driver = self.factory.create(role, FakeVisaResource({"*IDN?": idn}))
                self.assertIsInstance(driver, expected_class)
                self.assertEqual(idn, driver.identity.raw)

    def test_discovery_uses_model_to_classify_rohde_schwarz_instruments(self) -> None:
        self.assertEqual("spectrum_analyzer", self.factory.identify_role("R&S,FSV3030,1,1"))
        self.assertEqual("spectrum_analyzer", self.factory.identify_role("Rohde&Schwarz,FSVA3050,1,1"))
        self.assertEqual("signal_source", self.factory.identify_role("Rohde&Schwarz,SMB100B,1,1"))
        self.assertIsNone(self.factory.identify_role("Rohde&Schwarz,UNKNOWN,1,1"))
        source = self.factory.create("signal_source", FakeVisaResource({"*IDN?": "Rohde&Schwarz,SMB100B,1,1"}))
        self.assertIsInstance(source, AgilentE8251A)

    def test_noise_figure_models_are_discovered_and_routed_to_the_vendor_driver(self) -> None:
        for manufacturer, models, expected_driver in (
            ("Keysight Technologies", ("N9020B", "N9000A", "N9032B", "N9042B", "N8975B", "M9290A"), KeysightN9020A),
            ("Rohde&Schwarz", ("FSVA3050", "FSW-26", "FSWP26", "FPS13", "FSMR3026", "FPL1007", "ZNL6"), RohdeSchwarzFSV3030),
        ):
            for model in models:
                with self.subTest(model=model):
                    idn = f"{manufacturer},{model},1,1"
                    resource = FakeVisaResource({"*IDN?": idn})
                    role = self.factory.identify_role(idn)
                    self.assertEqual("spectrum_analyzer", role)
                    driver = self.factory.create(role, resource)
                    self.assertIsInstance(driver, expected_driver)
                    self.assertTrue(driver.supports_noise_figure)
                    self.assertEqual(["*IDN?"], resource.queries)

    def test_generic_spectrum_driver_does_not_enable_unrelated_noise_figure_protocols(self) -> None:
        for idn in ("Agilent,E4440A,1,1", "OTHER,N9020B,1,1", "Rohde&Schwarz,FPC1500,1,1"):
            with self.subTest(idn=idn):
                resource = FakeVisaResource({"*IDN?": idn})
                driver = self.factory.create("spectrum_analyzer", resource)
                self.assertFalse(driver.supports_noise_figure)

    def test_service_selects_rohde_schwarz_command_profile(self) -> None:
        resource = FakeVisaResource({"*IDN?": "Rohde&Schwarz,FPL1007,1,1"})
        service = InstrumentConnectionService(FakeConnector(resource), self.factory)

        state = service.connect("spectrum_analyzer", "192.168.1.2")
        service.spectrum_analyzer().select_spectrum_analyzer()

        self.assertEqual("FPL1007", state.model_name)
        self.assertEqual("RohdeSchwarzFSV3030", state.command_profile)
        self.assertEqual(["INST:SEL SAN"], resource.writes)

    def test_allows_configuring_the_unknown_power_supply_command_set(self) -> None:
        factory = SupportedInstrumentDriverFactory(
            fallback_drivers={"power_supply": UniTUDP3305SE}
        )

        driver = factory.create(
            "power_supply",
            FakeVisaResource({"*IDN?": "OTHER,PS-1000,1,1"}),
        )

        self.assertIsInstance(driver, UniTUDP3305SE)

    def test_service_keeps_unknown_model_connected_with_compatible_driver(self) -> None:
        resource = FakeVisaResource({"*IDN?": "OTHER,UNKNOWN,1,1"})
        service = InstrumentConnectionService(FakeConnector(resource), self.factory)

        state = service.connect("power_supply", "192.168.1.2")

        self.assertFalse(resource.closed)
        self.assertTrue(state.connected)
        self.assertEqual("UNKNOWN", state.model_name)
        self.assertEqual("RigolDP832", state.command_profile)
        self.assertIsInstance(service.power_supply(), RigolDP832)

    def test_service_closes_raw_resource_when_idn_query_fails(self) -> None:
        resource = FakeVisaResource({"*IDN?": OSError("timeout")})
        service = InstrumentConnectionService(FakeConnector(resource), self.factory)

        with self.assertRaises(InstrumentConnectionError):
            service.connect("power_supply", "192.168.1.2")

        self.assertTrue(resource.closed)
        self.assertFalse(service.state("power_supply").connected)

    def test_service_stores_typed_driver_and_identity(self) -> None:
        idn = "Keysight Technologies,N9020A,MY1,A.02"
        resource = FakeVisaResource({"*IDN?": idn})
        service = InstrumentConnectionService(FakeConnector(resource), self.factory)

        state = service.connect("spectrum_analyzer", "192.168.1.2")

        self.assertIsInstance(service.session("spectrum_analyzer"), KeysightN9020A)
        self.assertIs(service.session("spectrum_analyzer"), service.spectrum_analyzer())
        self.assertEqual("N9020A", state.model_name)
        self.assertEqual(idn, state.identity)


if __name__ == "__main__":
    unittest.main()
