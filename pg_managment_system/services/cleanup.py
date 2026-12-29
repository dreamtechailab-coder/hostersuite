"""Removing records entered by mistake, together with everything raised from them.

A wrongly added tenant or a wrong check-in usually already has invoices, payments
and a booking hanging off it, and Frappe refuses to delete a record that anything
links to. ``build_plan`` lists what would be removed (and what blocks removal);
``remove`` cancels and deletes it all in one go, newest first, or nothing at all.

Scopes:
* ``PG Tenant``    – the tenant and every stay, booking, invoice and payment of theirs.
* ``PG Occupancy`` – one stay, its invoices and the payments made against them. A
  booking it came from goes back to *Pending* (without a bed) so it can be allocated again.
"""

import frappe
from frappe import _

SCOPES = ("PG Tenant", "PG Occupancy")


def _all(doctype, filters, order_by="creation desc"):
	return frappe.get_all(doctype, filters=filters, pluck="name", order_by=order_by)


def _uniq(names):
	return list(dict.fromkeys(n for n in names if n))


def build_plan(doctype: str, name: str) -> dict:
	if doctype not in SCOPES:
		frappe.throw(_("Removing {0} with its records is not supported").format(_(doctype)))
	if not frappe.db.exists(doctype, name):
		frappe.throw(_("{0} {1} not found").format(_(doctype), name), frappe.DoesNotExistError)

	if doctype == "PG Tenant":
		tenant = name
		occupancies = _all("PG Occupancy", {"tenant": name})
		bookings = _all("PG Booking", {"tenant": name})
		invoices = _all("PG Rent Invoice", {"tenant": name})
		payments = _all("PG Payment", {"tenant": name})
		reset_bookings = []
	else:
		tenant = frappe.db.get_value("PG Occupancy", name, "tenant")
		occupancies = [name]
		bookings = []
		reset_bookings = _uniq(
			[frappe.db.get_value("PG Occupancy", name, "booking")] + _all("PG Booking", {"occupancy": name})
		)
		invoices = _all("PG Rent Invoice", {"occupancy": name})
		payments = _uniq(
			frappe.get_all(
				"PG Payment Allocation",
				filters={"parenttype": "PG Payment", "invoice": ("in", invoices or [""])},
				pluck="parent",
			)
		)

	blockers = []
	# A payment also settling invoices we are not removing must be corrected by hand.
	if payments:
		others = frappe.get_all(
			"PG Payment Allocation",
			filters={"parenttype": "PG Payment", "parent": ("in", payments), "invoice": ("not in", invoices or [""])},
			fields=["parent", "invoice"],
		)
		for row in others:
			blockers.append(
				_("Payment {0} is also allocated to invoice {1}. Cancel it first.").format(row.parent, row.invoice)
			)
	# Electricity is split between the occupants of a room; removing one would silently
	# change everybody else's share, so the reading has to be redone first.
	share_filters = {"parenttype": "PG Meter Reading", "occupancy": ("in", occupancies or [""])}
	readings = set(frappe.get_all("PG Electricity Share", filters=share_filters, pluck="parent"))
	if doctype == "PG Tenant":
		readings |= set(
			frappe.get_all("PG Electricity Share", filters={"parenttype": "PG Meter Reading", "tenant": name}, pluck="parent")
		)
	for reading in sorted(readings):
		blockers.append(
			_("Electricity reading {0} splits charges with this tenant. Delete that reading first.").format(reading)
		)

	docstatus = dict(
		frappe.get_all("PG Payment", filters={"name": ("in", payments or [""])}, fields=["name", "docstatus"], as_list=True)
	)
	inv_docstatus = dict(
		frappe.get_all("PG Rent Invoice", filters={"name": ("in", invoices or [""])}, fields=["name", "docstatus"], as_list=True)
	)
	return {
		"doctype": doctype,
		"name": name,
		"tenant": tenant,
		"tenant_name": frappe.db.get_value("PG Tenant", tenant, "full_name") if tenant else None,
		"occupancies": occupancies,
		"bookings": bookings,
		"reset_bookings": reset_bookings,
		"invoices": invoices,
		"payments": payments,
		"to_cancel": {
			"payments": [p for p in payments if docstatus.get(p) == 1],
			"invoices": [i for i in invoices if inv_docstatus.get(i) == 1],
		},
		"blockers": blockers,
	}


def check_permissions(plan: dict):
	"""The user must be allowed every step the removal takes."""
	needed = [(plan["doctype"], "delete")]
	if plan["occupancies"]:
		needed.append(("PG Occupancy", "delete"))
	if plan["bookings"]:
		needed.append(("PG Booking", "delete"))
	if plan["reset_bookings"]:
		needed.append(("PG Booking", "write"))
	if plan["invoices"]:
		needed.append(("PG Rent Invoice", "delete"))
	if plan["payments"]:
		needed.append(("PG Payment", "delete"))
	if plan["to_cancel"]["invoices"]:
		needed.append(("PG Rent Invoice", "cancel"))
	if plan["to_cancel"]["payments"]:
		needed.append(("PG Payment", "cancel"))
	for dt, ptype in needed:
		if not frappe.has_permission(dt, ptype):
			frappe.throw(_("Not permitted to {0} {1}").format(_(ptype), _(dt)), frappe.PermissionError)
	doc = frappe.get_doc(plan["doctype"], plan["name"])
	doc.check_permission("delete")


def remove(doctype: str, name: str) -> dict:
	plan = build_plan(doctype, name)
	if plan["blockers"]:
		frappe.throw("<br>".join(plan["blockers"]), title=_("Cannot remove"))
	check_permissions(plan)

	sp = f"pg_remove_{frappe.generate_hash(length=8)}"
	frappe.db.savepoint(sp)
	try:
		_execute(plan)
	except Exception:
		frappe.db.rollback(save_point=sp)
		raise
	frappe.db.release_savepoint(sp)
	return plan


def _execute(plan: dict):
	# 1. Reverse money first: cancelling a payment re-opens its invoices, after which
	#    the invoices can be cancelled (which also frees linked electricity charges).
	for p in plan["to_cancel"]["payments"]:
		frappe.get_doc("PG Payment", p).cancel()
	for i in plan["to_cancel"]["invoices"]:
		frappe.get_doc("PG Rent Invoice", i).cancel()
	# Newest first, so amended copies go before the documents they amend.
	for p in plan["payments"]:
		frappe.delete_doc("PG Payment", p)
	for i in plan["invoices"]:
		frappe.delete_doc("PG Rent Invoice", i)

	# 2. Bookings and stays link to each other; break that loop before deleting.
	occs = plan["occupancies"]
	if occs:
		frappe.db.set_value("PG Occupancy", {"name": ("in", occs)}, "booking", None, update_modified=False)
	for b in plan["reset_bookings"]:
		frappe.db.set_value("PG Booking", b, {"status": "Pending", "occupancy": None, "bed": None})
	for b in plan["bookings"]:
		frappe.db.set_value("PG Booking", b, {"status": "Cancelled", "occupancy": None}, update_modified=False)

	# 3. Stays free their beds in on_trash, bookings release reserved beds.
	for o in occs:
		frappe.delete_doc("PG Occupancy", o)
	for b in plan["bookings"]:
		frappe.delete_doc("PG Booking", b)

	if plan["doctype"] == "PG Tenant":
		# Announcements: delivery-log rows this tenant received, and "send to this tenant" targets.
		frappe.db.delete("PG Announcement Recipient", {"tenant": plan["name"]})
		frappe.db.delete("PG Announcement Target", {"target_doctype": "PG Tenant", "target_name": plan["name"]})
		frappe.delete_doc("PG Tenant", plan["name"])
