"""Bulk tenant import and removing records entered by mistake.

Run: bench --site <site> run-tests --module pg_managment_system.tests.test_import_cleanup
"""

import base64

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, today

from pg_managment_system.api import payment as payment_api
from pg_managment_system.api import resource as resource_api
from pg_managment_system.api import tenant as tenant_api
from pg_managment_system.api import tenant_import
from pg_managment_system.services.billing import build_invoice
from pg_managment_system.tests.test_workflows import make_property, make_tenant


def b64(text: str) -> str:
	return base64.b64encode(text.encode()).decode()


class TestTenantImport(FrappeTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		frappe.set_user("Administrator")
		cls.prop = make_property("_Test PG Import")
		base = frappe.get_doc("PG Room", {"property": cls.prop.name, "room_number": "101"})
		if not frappe.db.exists("PG Room", {"property": cls.prop.name, "room_number": "IMP1"}):
			frappe.get_doc({
				"doctype": "PG Room", "property": cls.prop.name, "building": base.building, "floor": base.floor,
				"room_number": "IMP1", "room_type": "Quad", "capacity": 4, "rent_per_bed": 7000, "rent_per_day": 400,
				"security_deposit": 5000,
			}).insert()

	def sheet(self, *rows):
		header = "Full Name *,Mobile *,Stay Type,Food,Room,Bed,Check-in Date,Monthly Rent"
		return b64("\r\n".join([header, *rows]) + "\r\n")

	def test_preview_saves_nothing_and_flags_bad_rows(self):
		content = self.sheet(
			"Imp One,9000000201,,,IMP1,,01-11-2026,6500",
			"Imp Dup,9000000201,,,,,,",  # same mobile as the row above
			",9000000203,,,,,,",  # no name
			"Imp Four,9000000204,Sometimes,,,,,",  # unknown stay type
		)
		res = tenant_import.preview_import(content, "t.csv", self.prop.name)["data"]
		self.assertEqual((res["valid"], res["failed"], res["checked_in"]), (1, 3, 1))
		self.assertEqual([r["row"] for r in res["rows"] if not r["ok"]], [3, 4, 5])
		self.assertIn("already registered", res["rows"][1]["error"])
		self.assertFalse(frappe.db.exists("PG Tenant", {"mobile": "9000000201"}))

	def test_import_creates_and_checks_in(self):
		content = self.sheet(
			"Imp Monthly,9000000211,Monthly,Without food,IMP1,,01-11-2026,6500",
			"Imp Daily,9000000212,Day-based,With food,IMP1,,,",
			"Imp Later,9000000213,,,,,,",
			"Imp Bad Room,9000000214,,,NOPE,,,",
		)
		res = tenant_import.run_import(content, "t.csv", self.prop.name)["data"]
		self.assertEqual((res["imported"], res["failed"], res["checked_in"]), (3, 1, 2))
		self.assertIn("not found", res["rows"][3]["error"])
		self.assertFalse(frappe.db.exists("PG Tenant", {"mobile": "9000000214"}))

		monthly = frappe.get_doc("PG Occupancy", {"tenant": res["rows"][0]["tenant"]})
		self.assertEqual((monthly.monthly_rent, monthly.food_included, str(monthly.check_in_date)), (6500, 0, "2026-11-01"))
		daily = frappe.get_doc("PG Occupancy", {"tenant": res["rows"][1]["tenant"]})
		self.assertEqual((daily.is_day_based, daily.daily_rate, daily.food_included), (1, 400, 1))
		self.assertEqual(frappe.db.get_value("PG Tenant", res["rows"][2]["tenant"], "status"), "Prospective")
		# imported check-ins do not send welcome messages
		self.assertFalse(frappe.db.exists("PG WhatsApp Message", {"reference_name": monthly.name}))

	def test_requires_header(self):
		with self.assertRaises(frappe.ValidationError):
			tenant_import.preview_import(b64("a,b\n1,2\n"), "t.csv", self.prop.name)


class TestRemoveWithRecords(FrappeTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		frappe.set_user("Administrator")
		cls.prop = make_property("_Test PG Cleanup")
		cls.room = frappe.get_value("PG Room", {"property": cls.prop.name, "room_number": "101"}, "name")

	def checked_in(self, mobile):
		bed = frappe.get_value("PG Bed", {"room": self.room, "status": "Vacant"}, "name")
		t = make_tenant(self.prop.name, f"Wrong {mobile}", mobile)
		res = tenant_api.check_in(t.name, bed, check_in_date=add_days(today(), -3))
		return t, frappe.get_doc("PG Occupancy", res["data"]["occupancy"]["name"]), bed

	def test_remove_tenant_with_paid_invoice(self):
		t, occ, bed = self.checked_in("9000000301")
		inv = build_invoice(occ.name, today())
		pay = payment_api.collect_payment(t.name, inv.total_amount, "Cash")["data"]["name"]

		plan = tenant_api.get_removal_plan("PG Tenant", t.name)["data"]
		self.assertTrue(plan["allowed"])
		self.assertEqual((plan["to_cancel"]["payments"], plan["to_cancel"]["invoices"]), ([pay], [inv.name]))

		tenant_api.remove_with_records("PG Tenant", t.name)
		for dt, name in (("PG Tenant", t.name), ("PG Occupancy", occ.name), ("PG Rent Invoice", inv.name), ("PG Payment", pay)):
			self.assertFalse(frappe.db.exists(dt, name), dt)
		self.assertEqual(frappe.db.get_value("PG Bed", bed, "status"), "Vacant")

	def test_undo_check_in_keeps_tenant(self):
		t, occ, bed = self.checked_in("9000000302")
		tenant_api.remove_with_records("PG Occupancy", occ.name)
		self.assertTrue(frappe.db.exists("PG Tenant", t.name))
		self.assertFalse(frappe.db.exists("PG Occupancy", occ.name))
		self.assertEqual(frappe.db.get_value("PG Bed", bed, "status"), "Vacant")

	def test_plain_bulk_delete_skips_linked(self):
		t, occ, _bed = self.checked_in("9000000303")
		free = make_tenant(self.prop.name, "Never Stayed", "9000000304")
		res = resource_api.delete_docs("PG Tenant", [t.name, free.name])["data"]
		self.assertEqual(res["deleted"], [free.name])
		self.assertEqual([f["name"] for f in res["failed"]], [t.name])
		tenant_api.remove_with_records("PG Tenant", t.name)
