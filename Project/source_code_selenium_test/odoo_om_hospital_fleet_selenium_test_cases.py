import os
import unittest
import uuid
import xmlrpc.client

from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait


class OdooRpcClient:

    def __init__(self, base_url, database, username, password):
        self.base_url = base_url.rstrip("/")
        self.database = database
        self.username = username
        self.password = password
        self.common = xmlrpc.client.ServerProxy("%s/xmlrpc/2/common" % self.base_url)
        self.uid = self.common.authenticate(self.database, self.username, self.password, {})
        if not self.uid:
            raise RuntimeError("Unable to authenticate against Odoo XML-RPC.")
        self.models = xmlrpc.client.ServerProxy("%s/xmlrpc/2/object" % self.base_url)

    def execute(self, model, method, args=None, kwargs=None):
        return self.models.execute_kw(
            self.database,
            self.uid,
            self.password,
            model,
            method,
            args or [],
            kwargs or {},
        )

    def ref(self, xmlid):
        module, name = xmlid.split(".")
        result = self.execute(
            "ir.model.data",
            "search_read",
            [[("module", "=", module), ("name", "=", name)]],
            {"fields": ["res_id"], "limit": 1},
        )
        if not result:
            raise RuntimeError("Unable to resolve XML ID %s" % xmlid)
        return result[0]["res_id"]

    def set_param(self, key, value):
        self.execute("ir.config_parameter", "set_param", [key, value])


class TestOdooOmHospitalFleetSelenium(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.base_url = os.getenv("ODOO_BASE_URL", "http://127.0.0.1:8069").rstrip("/")
        cls.database = os.getenv("ODOO_DB", "odoo15_eval")
        cls.username = os.getenv("ODOO_USERNAME", "admin")
        cls.password = os.getenv("ODOO_PASSWORD", "admin")
        cls.timeout = int(os.getenv("SELENIUM_TIMEOUT", "20"))

        cls.rpc = OdooRpcClient(cls.base_url, cls.database, cls.username, cls.password)
        cls.patient_menu_id = cls.rpc.ref("om_hospital.menu_patient")
        cls.patient_action_id = cls.rpc.ref("om_hospital.action_hospital_patient")
        cls.fleet_menu_id = cls.rpc.ref("fleet.fleet_vehicle_menu")
        cls.fleet_action_id = cls.rpc.ref("fleet.fleet_vehicle_action")

        chrome_options = Options()
        if os.getenv("SELENIUM_HEADLESS", "0") == "1":
            chrome_options.add_argument("--headless=new")
        chrome_options.add_argument("--window-size=1600,1200")
        chrome_options.add_argument("--no-sandbox")
        chrome_options.add_argument("--disable-dev-shm-usage")

        cls.driver = webdriver.Chrome(options=chrome_options)
        cls.wait = WebDriverWait(cls.driver, cls.timeout)

    @classmethod
    def tearDownClass(cls):
        try:
            cls.rpc.set_param("om_hospital.selenium_negative_bug", "0")
            cls.rpc.set_param("fleet.selenium_negative_bug", "0")
        finally:
            cls.driver.quit()
        super().tearDownClass()

    def setUp(self):
        self.rpc.set_param("om_hospital.selenium_negative_bug", "0")
        self.rpc.set_param("fleet.selenium_negative_bug", "0")
        self.ensure_logged_in()

    def unique_value(self, prefix):
        return "%s-%s" % (prefix, uuid.uuid4().hex[:8])

    def ensure_logged_in(self):
        self.driver.get("%s/web" % self.base_url)
        if "/web/login" in self.driver.current_url:
            self.perform_login()
        else:
            self.wait.until(EC.presence_of_element_located((By.CSS_SELECTOR, ".o_main_navbar")))

    def perform_login(self):
        self.driver.get("%s/web/login" % self.base_url)
        login_input = self.wait.until(EC.presence_of_element_located((By.NAME, "login")))
        login_input.clear()
        login_input.send_keys(self.username)

        password_input = self.driver.find_element(By.NAME, "password")
        password_input.clear()
        password_input.send_keys(self.password)
        self.driver.find_element(By.CSS_SELECTOR, "button[type='submit']").click()

        self.wait.until(lambda browser: "/web/login" not in browser.current_url)
        self.wait.until(EC.presence_of_element_located((By.CSS_SELECTOR, ".o_main_navbar")))

    def logout_to_login(self):
        self.driver.get("%s/web/session/logout?redirect=/web/login" % self.base_url)
        self.wait.until(EC.presence_of_element_located((By.NAME, "login")))

    def create_patient(self, **overrides):
        values = {
            "name": self.unique_value("Selenium Patient"),
            "age": 30,
            "gender": "female",
            "note": "Patient created for Selenium coverage",
        }
        values.update(overrides)
        patient_id = self.rpc.execute("hospital.patient", "create", [values])
        patient = self.rpc.execute("hospital.patient", "read", [[patient_id]], {"fields": ["name", "reference"]})[0]
        patient["id"] = patient_id
        return patient

    def create_doctor(self, **overrides):
        values = {
            "doctor_name": self.unique_value("Selenium Doctor"),
            "age": 45,
            "gender": "male",
        }
        values.update(overrides)
        doctor_id = self.rpc.execute("hospital.doctor", "create", [values])
        doctor = self.rpc.execute("hospital.doctor", "read", [[doctor_id]], {"fields": ["doctor_name"]})[0]
        doctor["id"] = doctor_id
        return doctor

    def create_appointment(self, patient_id, doctor_id):
        appointment_id = self.rpc.execute(
            "hospital.appointment",
            "create",
            [{"patient_id": patient_id, "doctor_id": doctor_id}],
        )
        appointment = self.rpc.execute(
            "hospital.appointment",
            "read",
            [[appointment_id]],
            {"fields": ["name"]},
        )[0]
        appointment["id"] = appointment_id
        return appointment

    def create_vehicle(self, with_future_driver=False):
        brand_name = self.unique_value("Selenium Brand")
        model_name = self.unique_value("Selenium Model")
        current_driver_name = self.unique_value("Current Driver")
        future_driver_name = self.unique_value("Future Driver")
        license_plate = self.unique_value("SEL")[:13].upper()

        brand_id = self.rpc.execute("fleet.vehicle.model.brand", "create", [{"name": brand_name}])
        model_id = self.rpc.execute(
            "fleet.vehicle.model",
            "create",
            [{"name": model_name, "brand_id": brand_id, "vehicle_type": "car"}],
        )
        current_driver_id = self.rpc.execute("res.partner", "create", [{"name": current_driver_name}])

        vehicle_values = {
            "model_id": model_id,
            "license_plate": license_plate,
            "driver_id": current_driver_id,
        }
        future_driver_id = False
        if with_future_driver:
            future_driver_id = self.rpc.execute("res.partner", "create", [{"name": future_driver_name}])
            vehicle_values["future_driver_id"] = future_driver_id

        vehicle_id = self.rpc.execute("fleet.vehicle", "create", [vehicle_values])
        return {
            "id": vehicle_id,
            "license_plate": license_plate,
            "current_driver_name": current_driver_name,
            "future_driver_name": future_driver_name,
            "future_driver_id": future_driver_id,
        }

    def open_patient_form(self, patient_id):
        self.driver.get(
            "%s/web#id=%s&model=hospital.patient&view_type=form&menu_id=%s&action=%s"
            % (self.base_url, patient_id, self.patient_menu_id, self.patient_action_id)
        )
        self.wait.until(EC.presence_of_element_located((By.CSS_SELECTOR, "button[name='action_open_appointments']")))

    def open_vehicle_form(self, vehicle_id):
        self.driver.get(
            "%s/web#id=%s&model=fleet.vehicle&view_type=form&menu_id=%s&action=%s"
            % (self.base_url, vehicle_id, self.fleet_menu_id, self.fleet_action_id)
        )
        self.wait.until(EC.presence_of_element_located((By.CSS_SELECTOR, "[name='driver_id']")))

    def test_01_odoo_login(self):
        self.logout_to_login()
        self.perform_login()

        self.assertIn("/web", self.driver.current_url)
        self.assertTrue(self.driver.find_element(By.CSS_SELECTOR, ".o_main_navbar").is_displayed())

    def test_02_om_hospital_positive_patient_form_renders(self):
        patient = self.create_patient()

        self.open_patient_form(patient["id"])

        self.assertIn(patient["name"], self.driver.title)
        self.assertEqual(self.driver.find_element(By.CSS_SELECTOR, "[name='reference']").text, patient["reference"])
        self.assertIn("Appointments", self.driver.find_element(By.CSS_SELECTOR, "button[name='action_open_appointments']").text)

    @unittest.expectedFailure
    def test_03_om_hospital_negative_patient_appointments_button_should_show_linked_appointment(self):
        patient = self.create_patient()
        doctor = self.create_doctor()
        appointment = self.create_appointment(patient["id"], doctor["id"])

        self.rpc.set_param("om_hospital.selenium_negative_bug", "1")
        try:
            self.open_patient_form(patient["id"])
            self.driver.find_element(By.CSS_SELECTOR, "button[name='action_open_appointments']").click()

            self.wait.until(lambda browser: "Appointments" in browser.title)
            self.wait.until(lambda browser: appointment["name"] in browser.page_source)
        finally:
            self.rpc.set_param("om_hospital.selenium_negative_bug", "0")

    def test_04_fleet_positive_vehicle_form_shows_current_driver(self):
        vehicle = self.create_vehicle(with_future_driver=False)

        self.open_vehicle_form(vehicle["id"])

        self.assertIn(vehicle["license_plate"], self.driver.title)
        self.assertEqual(
            self.driver.find_element(By.CSS_SELECTOR, "[name='driver_id'] span").text,
            vehicle["current_driver_name"],
        )

    @unittest.expectedFailure
    def test_05_fleet_negative_apply_new_driver_should_promote_future_driver(self):
        vehicle = self.create_vehicle(with_future_driver=True)

        self.rpc.set_param("fleet.selenium_negative_bug", "1")
        try:
            self.open_vehicle_form(vehicle["id"])
            self.driver.find_element(By.CSS_SELECTOR, "button[name='action_accept_driver_change']").click()

            self.wait.until(
                lambda browser: browser.find_element(By.CSS_SELECTOR, "[name='driver_id'] span").text
                == vehicle["future_driver_name"]
            )
        finally:
            self.rpc.set_param("fleet.selenium_negative_bug", "0")


if __name__ == "__main__":
    unittest.main(verbosity=2)