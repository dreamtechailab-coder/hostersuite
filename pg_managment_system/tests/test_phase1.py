"""Day-based stays, food charges and Data Import access.

Run: bench --site <site> run-tests --module pg_managment_system.tests.test_phase1
"""

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, getdate, today

from pg_managment_system.api import rent as rent_api
from pg_managment_system.api import tenant as tenant_api
from pg_managment_system.services.billing import build_day_invoice, build_invoice, generate_monthly_invoices
from pg_managment_system.tests.test_workflows import make_property, make_tenant
from pg_managment_system.utils import month_bounds


def vacant_bed(room):
	return frappe.get_value("PG Bed", {"room": room, "status": "Vacant"}, "name")


class TestPhase1(FrappeTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		frappe.set_user("Administrator")
		cls.prop = make_property("_Test PG Gamma")
		base = frappe.get_doc("PG Room", {"property": cls.prop.name, "room_number": "101"})
		room = frappe.get_doc("PG Room", {"property": cls.prop.name, "room_number": "D1"}) if frappe.db.exists(
			"PG Room", {"property": cls.prop.name, "room_number": "D1"}) else frappe.get_doc({
				"doctype": "PG Room", "property": cls.prop.name, "building": base.building, "floor": base.floor,
				"room_number": "D1", "room_type": "Dormitory", "capacity": 12, "rent_per_bed": 9000,
				"rent_per_day": 500}).insert()
		cls.room = room.name

	def check_in(self, mobile, **kw):
		t = make_tenant(self.prop.name, f"Guest {mobile}", mobile)
		res = tenant_api.check_in(t.name, vacant_bed(self.room), **kw)
		return frappe.get_doc("PG Occupancy", res["data"]["occupancy"]["name"])

	def test_day_based_defaults_from_tenant_and_room(self):
		t = make_tenant(self.prop.name, "Day Pref", "9000000101")
		frappe.db.set_value("PG Tenant", t.name, {"is_day_based": 1, "food_included": 0})
		res = tenant_api.check_in(t.name, vacant_bed(self.room), check_in_date=today(), generate_invoice=1)
		occ = frappe.get_doc("PG Occupancy", res["data"]["occupancy"]["name"])
		self.assertEqual((occ.is_day_based, occ.daily_rate, occ.monthly_rent, occ.food_included), (1, 500, 0, 0))
		self.assertIsNone(res["data"]["invoice"])  # day-based stays are not billed up front

	def test_day_invoice_counts_nights_and_continues(self):
		start = add_days(today(), -5)
		occ = self.check_in("9000000102", check_in_date=start, is_day_based=1, daily_rate=400, food_included=1,
							food_charge=100)
		preview = build_day_invoice(occ.name, add_days(start, 3), dry_run=True)
		self.assertEqual(preview["days"], 3)
		self.assertEqual(preview["total"], 3 * 400 + 3 * 100)

		inv = build_day_invoice(occ.name, add_days(start, 3), rate=450)  # rate overridden for this invoice
		self.assertEqual([i.item_type for i in inv.items], ["Rent", "Food"])
		self.assertEqual(inv.total_amount, 3 * 450 + 3 * 100)
		self.assertEqual(getdate(inv.period_end), getdate(add_days(start, 2)))

		res = tenant_api.check_out(occ.name, check_out_date=today(), generate_final_invoice=1)
		final = frappe.get_doc("PG Rent Invoice", res["data"]["invoice"])
		self.assertEqual(getdate(final.period_start), getdate(add_days(start, 3)))
		self.assertEqual(final.total_amount, 2 * 400 + 2 * 100)  # remaining 2 nights at the stay's rate
		self.assertIsNone(build_day_invoice(occ.name))  # fully billed

	def test_same_day_stay_is_one_day(self):
		occ = self.check_in("9000000103", check_in_date=today(), is_day_based=1, food_included=0)
		self.assertEqual(build_day_invoice(occ.name, today(), dry_run=True)["days"], 1)
		tenant_api.check_out(occ.name, check_out_date=today())

	def test_monthly_run_skips_day_based_and_bills_food(self):
		day = self.check_in("9000000104", check_in_date=str(month_bounds(today())[0]), is_day_based=1, food_included=0)
		monthly = self.check_in("9000000105", check_in_date=str(month_bounds(today())[0]), monthly_rent=9000,
								food_included=1, food_charge=3000)
		result = generate_monthly_invoices(today(), [self.prop.name], submit=False)
		occs = {frappe.db.get_value("PG Rent Invoice", n, "occupancy") for n in result["created"]}
		self.assertNotIn(day.name, occs)
		inv = frappe.get_doc("PG Rent Invoice", next(n for n in result["created"]
			if frappe.db.get_value("PG Rent Invoice", n, "occupancy") == monthly.name))
		self.assertEqual({i.item_type: i.amount for i in inv.items}, {"Rent": 9000, "Food": 3000})
		self.assertRaises(frappe.ValidationError, build_invoice, day.name)
		self.assertRaises(frappe.ValidationError, rent_api.create_invoice_for_occupancy, day.name)

	def test_day_based_requires_daily_rate(self):
		with self.assertRaises(frappe.ValidationError):
			self.check_in("9000000106", is_day_based=1, daily_rate=0, food_included=0)

	def test_billing_type_locked_after_invoice(self):
		occ = self.check_in("9000000107", check_in_date=add_days(today(), -2), is_day_based=1, food_included=0)
		build_day_invoice(occ.name, today())
		occ.reload()
		occ.is_day_based = 0
		occ.monthly_rent = 9000
		self.assertRaises(frappe.ValidationError, occ.save)

	def test_data_import_access(self):
		for role in ("PG Admin", "PG Manager"):
			self.assertTrue(frappe.db.exists("Custom DocPerm", {"parent": "Data Import", "role": role, "create": 1}))
		self.assertTrue(frappe.get_meta("PG Tenant").allow_import)
