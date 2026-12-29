"""Announcements: preview who will receive one, send it, and see its delivery report.

Drafts are created and edited through ``resource.save_doc`` (DocType ``PG Announcement``).
"""

import frappe
from frappe import _

from pg_managment_system.api.resource import serialize
from pg_managment_system.api.utils import parse_json, require_perm
from pg_managment_system.permissions import assert_property_access
from pg_managment_system.utils import get_settings

PREVIEW_LIMIT = 500


@frappe.whitelist(methods=["POST"])
def preview_recipients(property: str, audience: str = "All Tenants", targets=None, food_filter: str = "Everyone",
					   include_on_notice: int = 1, send_whatsapp: int = 1):
	"""Tenants an announcement with these settings would reach (nothing is saved)."""
	require_perm("PG Announcement", "create")
	assert_property_access(property)
	from pg_managment_system.services.announcements import resolve_recipients, whatsapp_template

	targets = parse_json(targets, []) or []
	rows = resolve_recipients(property, audience, targets, food_filter, bool(int(include_on_notice)))
	settings = get_settings()
	whatsapp = {"enabled": bool(settings.whatsapp_enabled), "template": whatsapp_template(),
				"reachable": sum(1 for r in rows if r.whatsapp_opt_in and r.mobile)}
	return {
		"data": {
			"count": len(rows),
			"recipients": [
				{"tenant": r.tenant, "tenant_name": r.tenant_name, "room_number": r.room_number,
				 "whatsapp": bool(r.whatsapp_opt_in and r.mobile)}
				for r in rows[:PREVIEW_LIMIT]
			],
			"whatsapp": whatsapp if int(send_whatsapp) else None,
		}
	}


@frappe.whitelist(methods=["POST"])
def send_announcement(name: str):
	doc = frappe.get_doc("PG Announcement", name)
	doc.check_permission("write")
	from pg_managment_system.services.announcements import send

	doc = send(name)
	msg = _("Announcement sent to {0} tenant(s)").format(doc.recipient_count)
	if doc.send_whatsapp:
		msg += " · " + _("{0} WhatsApp message(s) queued").format(doc.whatsapp_queued)
	return {"data": serialize(doc), "message": msg}


@frappe.whitelist(methods=["GET"])
def get_announcement(name: str):
	"""The announcement with each recipient's live WhatsApp delivery status."""
	doc = frappe.get_doc("PG Announcement", name)
	doc.check_permission("read")
	data = serialize(doc)
	messages = [r["whatsapp_message"] for r in data["recipients"] if r.get("whatsapp_message")]
	status = {}
	if messages:
		status = {
			m.name: m
			for m in frappe.get_all("PG WhatsApp Message", filters={"name": ("in", messages)},
									fields=["name", "status", "error", "sent_at"], ignore_permissions=True)
		}
	summary = {"Queued": 0, "Sent": 0, "Failed": 0}
	for r in data["recipients"]:
		m = status.get(r.get("whatsapp_message"))
		r["whatsapp_status"] = m.status if m else None
		r["whatsapp_error"] = m.error if m else None
		if m:
			summary[m.status] = summary.get(m.status, 0) + 1
	data["whatsapp_summary"] = summary
	return {"data": data}
