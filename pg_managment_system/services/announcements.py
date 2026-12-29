"""Announcements to selected tenants (by property, building, floor, room or by name).

Recipients are the tenants currently staying (active, and optionally on notice) that
match the audience. Each recipient is stored on the announcement, so the tenant app
can show it in their feed and track reads, and gets a WhatsApp message if they opted in.
"""

import re

import frappe
from frappe import _
from frappe.utils import now_datetime

from pg_managment_system.utils import get_settings

AUDIENCE_DOCTYPE = {
	"Buildings": "PG Building",
	"Floors": "PG Floor",
	"Rooms": "PG Room",
	"Selected Tenants": "PG Tenant",
}
# Which column of the joined occupancy/room row each target type filters on.
_TARGET_COLUMN = {"PG Building": "r.building", "PG Floor": "r.floor", "PG Room": "o.room", "PG Tenant": "o.tenant"}
TEMPLATE_PURPOSE = "Announcement"


def target_label(doctype: str, name: str) -> str:
	if doctype == "PG Building":
		return frappe.db.get_value(doctype, name, "building_name") or name
	if doctype == "PG Floor":
		floor, building = frappe.db.get_value(doctype, name, ["floor_name", "building"]) or (name, None)
		bname = frappe.db.get_value("PG Building", building, "building_name") if building else None
		return f"{bname} · {floor}" if bname else floor
	if doctype == "PG Room":
		return _("Room {0}").format(frappe.db.get_value(doctype, name, "room_number") or name)
	if doctype == "PG Tenant":
		return frappe.db.get_value(doctype, name, "full_name") or name
	return name


def resolve_recipients(property: str, audience: str = "All Tenants", targets: list[str] | None = None,
					   food_filter: str = "Everyone", include_on_notice: bool = True) -> list[dict]:
	statuses = ["Active", "On Notice"] if include_on_notice else ["Active"]
	conditions = ["o.property = %(property)s", "o.status in %(statuses)s"]
	params = {"property": property, "statuses": statuses}
	doctype = AUDIENCE_DOCTYPE.get(audience)
	if doctype:
		if not targets:
			return []
		conditions.append(f"{_TARGET_COLUMN[doctype]} in %(targets)s")
		params["targets"] = list(targets)
	if food_filter == "With Food":
		conditions.append("o.food_included = 1")
	elif food_filter == "Without Food":
		conditions.append("o.food_included = 0")
	return frappe.db.sql(
		f"""select o.tenant, t.full_name as tenant_name, o.room, r.room_number, t.mobile, t.whatsapp_opt_in
		from `tabPG Occupancy` o
		join `tabPG Tenant` t on t.name = o.tenant
		join `tabPG Room` r on r.name = o.room
		where {" and ".join(conditions)}
		order by r.room_number, t.full_name""",
		params,
		as_dict=True,
	)


def recipients_for(doc) -> list[dict]:
	return resolve_recipients(
		doc.property, doc.audience, [t.target_name for t in doc.targets], doc.food_filter or "Everyone",
		bool(doc.include_on_notice),
	)


def whatsapp_template() -> str | None:
	return frappe.db.get_value("PG WhatsApp Template", {"purpose": TEMPLATE_PURPOSE, "enabled": 1}, "name")


def _one_line(text: str) -> str:
	# Meta rejects template parameters containing new lines, tabs or 4+ spaces in a row.
	return re.sub(r"\s+", " ", text or "").strip()


def send(name: str):
	"""Resolve recipients, store them on the announcement and queue WhatsApp messages."""
	doc = frappe.get_doc("PG Announcement", name)
	if doc.status == "Sent":
		frappe.throw(_("This announcement has already been sent"))
	recipients = recipients_for(doc)
	if not recipients:
		frappe.throw(_("No tenants match this audience"))

	settings = get_settings()
	template = whatsapp_template() if doc.send_whatsapp else None
	whatsapp_off_reason = None
	if doc.send_whatsapp and not settings.whatsapp_enabled:
		whatsapp_off_reason = _("WhatsApp is disabled")
	elif doc.send_whatsapp and not template:
		whatsapp_off_reason = _("No enabled 'Announcement' WhatsApp template")
	meta = bool(template and frappe.db.get_value("PG WhatsApp Template", template, "meta_template_name"))

	from pg_managment_system.services.whatsapp import queue_message

	doc.recipients = []
	queued = skipped = 0
	for r in recipients:
		row = {"tenant": r.tenant, "tenant_name": r.tenant_name, "room": r.room, "room_number": r.room_number,
			   "mobile": r.mobile}
		if not doc.send_whatsapp:
			pass
		elif whatsapp_off_reason:
			row["whatsapp_note"] = whatsapp_off_reason
			skipped += 1
		elif not r.whatsapp_opt_in:
			row["whatsapp_note"] = _("Opted out of WhatsApp")
			skipped += 1
		elif not r.mobile:
			row["whatsapp_note"] = _("No mobile number")
			skipped += 1
		else:
			ctx = {"tenant_name": r.tenant_name, "property": doc.property, "organization": settings.organization_name,
				   "title": doc.title, "message": _one_line(doc.message) if meta else doc.message,
				   "room": r.room_number}
			log = queue_message(r.tenant, template, ctx, "PG Announcement", doc.name)
			row["whatsapp_message"] = log.name
			queued += 1
		doc.append("recipients", row)

	doc.update({"status": "Sent", "sent_on": now_datetime(), "sent_by": frappe.session.user,
				"recipient_count": len(recipients), "whatsapp_queued": queued, "whatsapp_skipped": skipped})
	doc.flags.sending = True
	doc.save()
	return doc
