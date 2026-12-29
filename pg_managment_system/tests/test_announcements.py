"""Announcements to selected tenants.

Run: bench --site <site> run-tests --module pg_managment_system.tests.test_announcements
"""

import frappe
from frappe.tests.utils import FrappeTestCase

from pg_managment_system.api import announcement as ann_api
from pg_managment_system.api import tenant as tenant_api
from pg_managment_system.services.announcements import resolve_recipients
from pg_managment_system.tests.test_workflows import make_property, make_tenant


class TestAnnouncements(FrappeTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		frappe.set_user("Administrator")
		cls.prop = make_property("_Test PG Ann").name
		cls.other = make_property("_Test PG Ann Other").name
		base = frappe.get_doc("PG Room", {"property": cls.prop, "room_number": "101"})
		cls.block_a = base.building
		cls.block_b = frappe.get_doc({"doctype": "PG Building", "property": cls.prop, "building_name": "Block B"}).insert().name
		floor_b = frappe.get_doc({"doctype": "PG Floor", "property": cls.prop, "building": cls.block_b,
								  "floor_name": "First"}).insert().name
		cls.room_a = base.name
		cls.room_b = frappe.get_doc({"doctype": "PG Room", "property": cls.prop, "building": cls.block_b, "floor": floor_b,
									 "room_number": "201", "room_type": "Double", "capacity": 2, "rent_per_bed": 8000}).insert().name

		def stay(name, mobile, room, food, opt_in=1):
			t = make_tenant(cls.prop, name, mobile)
			frappe.db.set_value("PG Tenant", t.name, "whatsapp_opt_in", opt_in)
			bed = frappe.get_value("PG Bed", {"room": room, "status": "Vacant"}, "name")
			tenant_api.check_in(t.name, bed, food_included=food)
			return t.name

		cls.a1 = stay("Ann A1", "9100000001", cls.room_a, 1)
		cls.a2 = stay("Ann A2", "9100000002", cls.room_a, 0, opt_in=0)
		cls.b1 = stay("Ann B1", "9100000003", cls.room_b, 1)
		cls.prospect = make_tenant(cls.prop, "Not staying", "9100000004").name

		settings = frappe.get_single("PG Settings")
		settings.whatsapp_enabled = 1
		settings.flags.ignore_mandatory = True
		settings.save(ignore_permissions=True)

	def tearDown(self):
		frappe.set_user("Administrator")

	def tenants(self, **kw):
		return {r.tenant for r in resolve_recipients(self.prop, **kw)}

	def test_audiences(self):
		self.assertEqual(self.tenants(), {self.a1, self.a2, self.b1})  # only people staying
		self.assertEqual(self.tenants(audience="Buildings", targets=[self.block_a]), {self.a1, self.a2})
		self.assertEqual(self.tenants(audience="Rooms", targets=[self.room_b]), {self.b1})
		self.assertEqual(self.tenants(audience="Selected Tenants", targets=[self.a2, self.prospect]), {self.a2})
		self.assertEqual(self.tenants(audience="Rooms", targets=[]), set())

	def test_food_and_notice_filters(self):
		self.assertEqual(self.tenants(food_filter="Without Food"), {self.a2})
		self.assertEqual(self.tenants(food_filter="With Food"), {self.a1, self.b1})
		occ = frappe.get_value("PG Occupancy", {"tenant": self.b1, "status": "Active"}, "name")
		tenant_api.give_notice(occ)
		self.assertNotIn(self.b1, self.tenants(include_on_notice=False))

	def new(self, **kw):
		return frappe.get_doc({"doctype": "PG Announcement", "property": self.prop, "title": "WiFi maintenance",
							   "message": "WiFi in Block A is down.\nBack by 5pm tomorrow.", **kw}).insert()

	def test_send_queues_whatsapp_and_locks(self):
		doc = self.new(audience="Buildings", targets=[{"target_doctype": "PG Building", "target_name": self.block_a}])
		self.assertEqual(doc.targets[0].target_label, "Block A")
		res = ann_api.send_announcement(doc.name)["data"]
		self.assertEqual((res["status"], res["recipient_count"], res["whatsapp_queued"], res["whatsapp_skipped"]),
						 ("Sent", 2, 1, 1))
		notes = {r["tenant"]: r.get("whatsapp_note") for r in res["recipients"]}
		self.assertEqual(notes[self.a2], "Opted out of WhatsApp")
		msg = frappe.get_doc("PG WhatsApp Message", {"reference_name": doc.name})
		self.assertIn("WiFi maintenance", msg.message)
		report = ann_api.get_announcement(doc.name)["data"]
		self.assertEqual(report["whatsapp_summary"]["Queued"], 1)

		doc.reload()
		doc.title = "changed"
		self.assertRaises(frappe.ValidationError, doc.save)
		self.assertRaises(frappe.ValidationError, ann_api.send_announcement, doc.name)

	def test_targets_must_match_audience_and_property(self):
		with self.assertRaises(frappe.ValidationError):
			self.new(audience="Rooms", targets=[{"target_doctype": "PG Building", "target_name": self.block_a}])
		other_room = frappe.get_value("PG Room", {"property": self.other}, "name")
		with self.assertRaises(frappe.ValidationError):
			self.new(audience="Rooms", targets=[{"target_doctype": "PG Room", "target_name": other_room}])
		with self.assertRaises(frappe.ValidationError):
			self.new(audience="Floors", targets=[])

	def test_no_whatsapp_option(self):
		doc = self.new(send_whatsapp=0)
		res = ann_api.send_announcement(doc.name)["data"]
		self.assertEqual((res["recipient_count"], res["whatsapp_queued"]), (3, 0))
		self.assertFalse(frappe.db.exists("PG WhatsApp Message", {"reference_name": doc.name}))

	def test_manager_scoped_to_property(self):
		mgr = "pg-ann-manager@example.com"
		if not frappe.db.exists("User", mgr):
			u = frappe.get_doc({"doctype": "User", "email": mgr, "first_name": "Ann", "send_welcome_email": 0})
			u.append("roles", {"role": "PG Manager"})
			u.insert(ignore_permissions=True)
			frappe.get_doc({"doctype": "User Permission", "user": mgr, "allow": "PG Property",
							"for_value": self.other}).insert(ignore_permissions=True)
		doc = self.new()
		frappe.set_user(mgr)
		self.assertRaises(frappe.PermissionError, ann_api.get_announcement, doc.name)
		self.assertRaises(frappe.PermissionError, ann_api.preview_recipients, self.prop)
