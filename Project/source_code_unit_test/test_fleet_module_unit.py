# import unittest
# from odoo.tests import common, new_test_user
# from odoo import fields
#
#
# class TestFleetExtra(common.TransactionCase):
#
#     def setUp(self):
#         super().setUp()
#         self.user = new_test_user(self.env, "test fleet user", groups="base.group_user")
#         brand = self.env["fleet.vehicle.model.brand"].create({"name": "Toyota"})
#         self.model = self.env["fleet.vehicle.model"].create({
#             "brand_id": brand.id,
#             "name": "Corolla",
#         })
#
#     def _create_vehicle(self, plan_to_change_car=False):
#         return self.env["fleet.vehicle"].create({
#             "model_id": self.model.id,
#             "driver_id": self.user.partner_id.id,
#             "plan_to_change_car": plan_to_change_car,
#         })
#
#     def test_odometer_log(self):
#         """Odometer log entry should update the vehicle's odometer value."""
#         car = self._create_vehicle()
#         self.env["fleet.vehicle.odometer"].create({
#             "vehicle_id": car.id,
#             "value": 15000.0,
#             "date": fields.Date.today(),
#         })
#         car.invalidate_cache()
#         self.assertEqual(car.odometer, 15000.0)
#
#     def test_plan_to_change_car_flag(self):
#         """Vehicles marked for change should appear in filtered search."""
#         car_keep = self._create_vehicle(plan_to_change_car=False)
#         car_change = self._create_vehicle(plan_to_change_car=True)
#
#         result = self.env["fleet.vehicle"].search([
#             ("plan_to_change_car", "=", True),
#             ("id", "=", car_change.id),
#         ])
#         result_keep = self.env["fleet.vehicle"].search([
#             ("plan_to_change_car", "=", False),
#             ("id", "=", car_keep.id),
#         ])
#         self.assertEqual(result, car_change)
#         self.assertTrue(result_keep)
#
#     def test_contract_not_due_without_log(self):
#         """Vehicle with no contract should not be due soon or overdue."""
#         car = self._create_vehicle()
#
#         due_soon = self.env["fleet.vehicle"].search([
#             ("contract_renewal_due_soon", "=", True),
#             ("id", "=", car.id),
#         ])
#         overdue = self.env["fleet.vehicle"].search([
#             ("contract_renewal_overdue", "=", True),
#             ("id", "=", car.id),
#         ])
#         self.assertFalse(due_soon)
#         self.assertFalse(overdue)
#
#     def test_vehicle_brand_and_model(self):
#         """Vehicle should be linked to the correct brand and model."""
#         car = self._create_vehicle()
#         self.assertEqual(car.model_id, self.model)
#         self.assertEqual(car.model_id.brand_id.name, "Toyota")
#         self.assertEqual(car.model_id.name, "Corolla")
#
#     def test_vehicle_driver(self):
#         """Vehicle should be assigned to the correct driver."""
#         car = self._create_vehicle()
#         self.assertEqual(car.driver_id, self.user.partner_id)
#
#
# if __name__ == '__main__':
#     unittest.main()
# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import fields
from odoo.tests.common import TransactionCase


class TestFleetProjectUnit(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Brand = cls.env["fleet.vehicle.model.brand"]
        cls.Model = cls.env["fleet.vehicle.model"]
        cls.Vehicle = cls.env["fleet.vehicle"]
        cls.Partner = cls.env["res.partner"]
        cls.Odometer = cls.env["fleet.vehicle.odometer"]
        cls.AssignationLog = cls.env["fleet.vehicle.assignation.log"]
        cls.Contract = cls.env["fleet.vehicle.log.contract"]
        cls.Service = cls.env["fleet.vehicle.log.services"]
        cls.ServiceType = cls.env["fleet.service.type"]
        cls.brand = cls.Brand.create({"name": "Project Brand"})
        cls.model = cls.Model.create({
            "name": "Project Model",
            "brand_id": cls.brand.id,
            "vehicle_type": "car",
        })
        cls.service_type = cls.ServiceType.create({
            "name": "Project Service Type",
            "category": "service",
        })

    def _create_partner(self, name):
        return self.Partner.create({"name": name})

    def _create_vehicle(self, license_plate, driver=None, **overrides):
        values = {
            "model_id": self.model.id,
            "license_plate": license_plate,
        }
        if driver:
            values["driver_id"] = driver.id
        values.update(overrides)
        return self.Vehicle.create(values)

    def test_vehicle_name_is_computed_from_brand_model_and_plate(self):
        vehicle = self._create_vehicle("FLEET-001")

        self.assertEqual(vehicle.name, "Project Brand/Project Model/FLEET-001")

    def test_setting_odometer_creates_logs_and_updates_vehicle_value(self):
        vehicle = self._create_vehicle("FLEET-002")

        vehicle.odometer = 1200
        vehicle.odometer = 1450
        vehicle.invalidate_cache()
        odometer_logs = self.Odometer.search([("vehicle_id", "=", vehicle.id)], order="id asc")

        self.assertEqual(len(odometer_logs), 2)
        self.assertEqual(odometer_logs.mapped("value"), [1200, 1450])
        self.assertEqual(vehicle.odometer, 1450)

    def test_driver_history_is_created_on_create_and_reassignment(self):
        first_driver = self._create_partner("First Driver")
        second_driver = self._create_partner("Second Driver")
        vehicle = self._create_vehicle("FLEET-003", driver=first_driver)

        vehicle.write({"driver_id": second_driver.id})
        history = self.AssignationLog.search([("vehicle_id", "=", vehicle.id)], order="id asc")

        self.assertEqual(len(history), 2)
        self.assertEqual(history.mapped("driver_id"), first_driver | second_driver)

    def test_accepting_future_driver_moves_driver_and_clears_plan_flag(self):
        current_driver = self._create_partner("Current Driver")
        future_driver = self._create_partner("Future Driver")
        vehicle = self._create_vehicle("FLEET-004", driver=current_driver)

        vehicle.write({"future_driver_id": future_driver.id})
        future_driver.invalidate_cache()
        self.assertTrue(future_driver.plan_to_change_car)

        vehicle.action_accept_driver_change()
        vehicle.invalidate_cache()
        future_driver.invalidate_cache()

        self.assertEqual(vehicle.driver_id, future_driver)
        self.assertFalse(vehicle.future_driver_id)
        self.assertFalse(future_driver.plan_to_change_car)

    def test_contract_dates_and_vehicle_archive_update_linked_records(self):
        driver = self._create_partner("Archive Driver")
        vehicle = self._create_vehicle("FLEET-005", driver=driver)
        contract = self.Contract.create({"vehicle_id": vehicle.id})
        service = self.Service.create({
            "vehicle_id": vehicle.id,
            "service_type_id": self.service_type.id,
            "description": "Archive propagation check",
        })

        contract.write({"start_date": fields.Date.add(fields.Date.today(), days=2)})
        self.assertEqual(contract.state, "futur")

        contract.write({
            "start_date": fields.Date.today(),
            "expiration_date": fields.Date.add(fields.Date.today(), days=2),
        })
        self.assertEqual(contract.state, "open")

        contract.write({"expiration_date": fields.Date.add(fields.Date.today(), days=-2)})
        self.assertEqual(contract.state, "expired")

        vehicle.write({"active": False})
        contract.invalidate_cache()
        service.invalidate_cache()

        self.assertFalse(contract.active)
        self.assertFalse(service.active)