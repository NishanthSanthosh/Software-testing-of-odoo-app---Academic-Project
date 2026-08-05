# -*- coding: utf-8 -*-

from odoo.exceptions import ValidationError
from odoo.tests.common import TransactionCase


class TestOmHospitalUnit(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Patient = cls.env["hospital.patient"]
        cls.Appointment = cls.env["hospital.appointment"]

    def test_01_create_patient(self):
        patient = self.Patient.create({
            "name": "Test Patient",
            "gender": "male",
        })
        self.assertEqual(patient.name, "Test Patient")
        self.assertEqual(patient.gender, "male")

    def test_02_patient_gender_female(self):
        patient = self.Patient.create({
            "name": "Female Patient",
            "gender": "female",
        })
        self.assertEqual(patient.gender, "female")

    def test_03_create_appointment(self):
        patient = self.Patient.create({"name": "Appointment Patient"})
        appointment = self.Appointment.create({
            "patient_id": patient.id,
        })
        self.assertEqual(appointment.patient_id.id, patient.id)

    def test_04_multiple_patients(self):
        p1 = self.Patient.create({"name": "Patient One"})
        p2 = self.Patient.create({"name": "Patient Two"})
        self.assertNotEqual(p1.id, p2.id)

    def test_05_patient_name_not_empty(self):
        patient = self.Patient.create({"name": "Valid Patient"})
        self.assertTrue(len(patient.name) > 0)