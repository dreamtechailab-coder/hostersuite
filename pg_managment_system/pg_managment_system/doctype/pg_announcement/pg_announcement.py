# Copyright (c) 2026, Maharajan and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document

from pg_managment_system.services.announcements import AUDIENCE_DOCTYPE, target_label


class PGAnnouncement(Document):
	def validate(self):
		before = self.get_doc_before_save()
		if before and before.status == "Sent" and not self.flags.sending:
			frappe.throw(_("A sent announcement cannot be edited. Create a new one instead."))
		if self.is_new() and not self.flags.sending:
			self.status = "Draft"
		self.title = (self.title or "").strip()
		self.message = (self.message or "").strip()
		if not self.message:
			frappe.throw(_("Message is required"))
		self.validate_targets()

	def validate_targets(self):
		doctype = AUDIENCE_DOCTYPE.get(self.audience)
		if not doctype:
			self.targets = []
			return
		seen = set()
		rows = []
		for row in self.targets:
			if row.target_doctype != doctype:
				frappe.throw(_("Row {0}: choose a {1}").format(row.idx, _(doctype)))
			if row.target_name in seen:
				continue
			seen.add(row.target_name)
			prop = frappe.db.get_value(doctype, row.target_name, "property")
			if prop is None:
				frappe.throw(_("{0} {1} not found").format(_(doctype), row.target_name))
			if prop != self.property:
				frappe.throw(_("{0} {1} does not belong to property {2}").format(_(doctype), row.target_name, self.property))
			row.target_label = target_label(doctype, row.target_name)
			rows.append(row)
		self.targets = rows
		if not rows:
			frappe.throw(_("Choose at least one target for '{0}'").format(_(self.audience)))
