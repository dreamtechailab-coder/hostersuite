"""Bulk import of tenants from a CSV / Excel sheet, optionally checking each one in.

The sheet is uploaded as base64 and parsed here. ``preview_import`` and
``run_import`` run exactly the same code; a preview rolls everything back, so what
it reports (including duplicate mobiles inside the file and beds taken by an earlier
row) is what the import will do. Each row is independent: a bad row is reported and
skipped, it never stops the others.
"""

import base64
import datetime
import re

import frappe
from frappe import _
from frappe.utils import cint, flt, getdate, strip_html, today

from pg_managment_system.api.utils import require_perm
from pg_managment_system.permissions import assert_property_access

MAX_ROWS = 2000
MAX_FILE_BYTES = 5 * 1024 * 1024

# key, label, required, help, example
COLUMNS = [
	("full_name", "Full Name", True, "", "Ravi Kumar"),
	("mobile", "Mobile", True, "10-15 digits", "9876543210"),
	("email", "Email", False, "", "ravi@example.com"),
	("gender", "Gender", False, "Male / Female / Other", "Male"),
	("property", "Property", False, "Leave blank to use the property chosen while importing", ""),
	("date_of_birth", "Date of Birth", False, "DD-MM-YYYY", "15-08-2001"),
	("occupation", "Occupation", False, "", "Student"),
	("organization", "Company / College", False, "", "Anna University"),
	("permanent_address", "Permanent Address", False, "", "12, Main Road, Madurai"),
	("id_type", "ID Type", False, "Aadhaar / PAN / Passport / Driving License / Voter ID", "Aadhaar"),
	("id_number", "ID Number", False, "", "123412341234"),
	("org_id_type", "Office / Student ID Type", False, "Office ID / Student ID", "Student ID"),
	("org_id_number", "Office / Student ID Number", False, "", "AU2023001"),
	("stay_type", "Stay Type", False, "Monthly (default) / Day-based", "Monthly"),
	("food", "Food", False, "With food (default) / Without food", "With food"),
	("emergency_contact_name", "Emergency Contact Name", False, "", "Kumar"),
	("emergency_contact_phone", "Emergency Contact Phone", False, "", "9876500000"),
	("whatsapp_opt_in", "WhatsApp Opt-in", False, "Yes (default) / No", "Yes"),
	("notes", "Notes", False, "", ""),
	("building", "Building", False, "Only needed when the room number repeats across buildings", ""),
	("room", "Room", False, "Room number. Fill to check the tenant in", "101"),
	("bed", "Bed", False, "Bed label. Blank = first vacant bed in the room", ""),
	("check_in_date", "Check-in Date", False, "DD-MM-YYYY. Blank = today", "01-11-2026"),
	("monthly_rent", "Monthly Rent", False, "Blank = room's rent per bed", "8000"),
	("daily_rate", "Daily Rate", False, "Day-based stays. Blank = room's rent per day", ""),
	("food_charge", "Food Charge", False, "Per month (per day for day-based). 0 if included in rent", "0"),
	("security_deposit", "Security Deposit", False, "Blank = room's deposit", "10000"),
	("rent_due_day", "Rent Due Day", False, "1-28. Blank = default from settings", "5"),
]
KEYS = [c[0] for c in COLUMNS]

TRUE = {"1", "y", "yes", "true", "with", "with food", "day", "daily", "day based", "day-based", "daybased"}
FALSE = {"0", "n", "no", "false", "without", "without food", "monthly", "month"}
DATE_FORMATS = ("%d-%m-%Y", "%d/%m/%Y", "%d.%m.%Y", "%Y-%m-%d", "%Y/%m/%d", "%d-%m-%y", "%d/%m/%y")


def _norm(text) -> str:
	return re.sub(r"[^a-z0-9]+", "_", str(text or "").lower().replace("*", "")).strip("_")


ALIASES = {**{_norm(label): key for key, label, *_ in COLUMNS}, **{k: k for k in KEYS}}
ALIASES.update({"name": "full_name", "phone": "mobile", "mobile_number": "mobile", "is_day_based": "stay_type",
				"day_based": "stay_type", "food_included": "food", "with_food": "food", "room_number": "room",
				"bed_label": "bed", "organisation": "organization", "company": "organization", "college": "organization",
				"rent": "monthly_rent", "deposit": "security_deposit", "address": "permanent_address"})


@frappe.whitelist(methods=["GET"])
def get_template():
	"""Columns of the import sheet (the client builds the downloadable template from these)."""
	require_perm("PG Tenant", "create")
	return {
		"data": {
			"columns": [
				{"key": k, "label": label, "required": req, "help": help_, "example": ex}
				for k, label, req, help_, ex in COLUMNS
			],
			"max_rows": MAX_ROWS,
		}
	}


@frappe.whitelist(methods=["POST"])
def preview_import(content: str, filename: str, property: str | None = None):
	return {"data": _process(content, filename, property, dry_run=True)}


@frappe.whitelist(methods=["POST"])
def run_import(content: str, filename: str, property: str | None = None):
	result = _process(content, filename, property, dry_run=False)
	if result["imported"]:
		message = _("Imported {0} tenant(s)").format(result["imported"])
		if result["failed"]:
			message += _(", {0} row(s) skipped").format(result["failed"])
	else:
		message = _("Nothing was imported")
	return {"data": result, "message": message}


# ------------------------------------------------------------------ parsing
def read_sheet(content: str, filename: str) -> list[tuple[int, dict]]:
	"""(spreadsheet line number, {column key: value}) for every non-empty row under the header."""
	try:
		raw = base64.b64decode(content.split(",", 1)[-1], validate=False)
	except Exception:
		frappe.throw(_("Could not read the uploaded file"))
	if len(raw) > MAX_FILE_BYTES:
		frappe.throw(_("File is too large (max {0} MB)").format(MAX_FILE_BYTES // (1024 * 1024)))
	ext = (filename or "").rsplit(".", 1)[-1].lower()
	if ext == "xlsx":
		from frappe.utils.xlsxutils import read_xlsx_file_from_attached_file

		try:
			table = read_xlsx_file_from_attached_file(fcontent=raw)
		except Exception:
			frappe.throw(_("Could not read the Excel file. Save it as .xlsx or .csv and try again."))
	elif ext == "csv":
		from frappe.utils.csvutils import read_csv_content

		table = read_csv_content(raw)
	else:
		frappe.throw(_("Upload a .csv or .xlsx file"))

	lines = [(no, r) for no, r in enumerate(table or [], start=1) if any(_cell(c) for c in r)]
	if not lines:
		frappe.throw(_("The file is empty"))
	header = [ALIASES.get(_norm(h)) for h in lines[0][1]]
	if "full_name" not in header or "mobile" not in header:
		frappe.throw(_("The first row must hold the column names, including 'Full Name' and 'Mobile'. "
					   "Download the template to see them."))
	rows = []
	for line_no, line in lines[1:]:
		row = {}
		for key, value in zip(header, line):
			if key and key not in row:
				row[key] = value
		rows.append((line_no, row))
	if len(rows) > MAX_ROWS:
		frappe.throw(_("At most {0} rows can be imported at a time; split the file").format(MAX_ROWS))
	return rows


def _cell(value) -> str:
	if value is None:
		return ""
	if isinstance(value, float) and value.is_integer():
		value = int(value)  # Excel stores mobiles / IDs as numbers
	return str(value).strip()


def _date(value, label):
	if value in (None, ""):
		return None
	if isinstance(value, datetime.datetime):
		return value.date()
	if isinstance(value, datetime.date):
		return value
	text = _cell(value).split(" ")[0]
	for fmt in DATE_FORMATS:
		try:
			return datetime.datetime.strptime(text, fmt).date()
		except ValueError:
			continue
	frappe.throw(_("{0}: '{1}' is not a date (use DD-MM-YYYY)").format(label, text))


def _flag(value, label, default=0) -> int:
	text = _cell(value).lower()
	if not text:
		return default
	if text in TRUE:
		return 1
	if text in FALSE:
		return 0
	frappe.throw(_("{0}: '{1}' is not understood").format(label, _cell(value)))


def _number(value, label):
	text = _cell(value).replace(",", "")
	if not text:
		return None
	try:
		number = float(text)
	except ValueError:
		frappe.throw(_("{0}: '{1}' is not a number").format(label, _cell(value)))
	if number < 0:
		frappe.throw(_("{0} cannot be negative").format(label))
	return number


def _select(doctype, fieldname, value, label):
	text = _cell(value)
	if not text:
		return None
	options = [o for o in (frappe.get_meta(doctype).get_field(fieldname).options or "").split("\n") if o]
	for option in options:
		if option.lower() == text.lower():
			return option
	frappe.throw(_("{0}: '{1}' must be one of {2}").format(label, text, ", ".join(options)))


# ------------------------------------------------------------------ import
def _process(content, filename, default_property, dry_run):
	require_perm("PG Tenant", "create")
	rows = read_sheet(content, filename)
	if default_property:
		assert_property_access(default_property)
	cache = {"property": {}, "room": {}}
	results = []
	outer = f"pg_imp_{frappe.generate_hash(length=8)}"
	frappe.db.savepoint(outer)
	frappe.flags.in_pg_import = True
	try:
		for line_no, row in rows:
			if not any(_cell(v) for v in row.values()):
				continue  # only unmapped columns filled
			sp = f"pg_row_{line_no}"
			frappe.db.savepoint(sp)
			try:
				results.append({"row": line_no, "ok": True, **_import_row(row, default_property, cache)})
			except Exception as e:
				frappe.db.rollback(save_point=sp)
				if not isinstance(e, frappe.ValidationError | frappe.PermissionError):
					frappe.log_error(f"Tenant import failed (row {line_no})")
				results.append({
					"row": line_no,
					"ok": False,
					"full_name": _cell(row.get("full_name")),
					"mobile": _cell(row.get("mobile")),
					"error": _error_text(e),
				})
			else:
				frappe.db.release_savepoint(sp)
	finally:
		frappe.flags.in_pg_import = False
		frappe.clear_messages()
		if dry_run:
			frappe.db.rollback(save_point=outer)
	ok = sum(1 for r in results if r["ok"])
	return {
		"dry_run": dry_run,
		"total": len(results),
		"valid": ok,
		"imported": 0 if dry_run else ok,
		"failed": len(results) - ok,
		"checked_in": sum(1 for r in results if r["ok"] and r.get("room")),
		"rows": results,
	}


def _error_text(e) -> str:
	text = strip_html(str(e)).strip() if str(e) else ""
	if not text:
		messages = frappe.get_message_log()
		text = strip_html(messages[-1].get("message", "")) if messages else ""
	frappe.clear_last_message()
	return text or _("Could not import this row")


def _property(value, default, cache):
	text = _cell(value)
	if not text:
		if not default:
			frappe.throw(_("Property is missing: fill the Property column or choose a property"))
		return default
	if text not in cache["property"]:
		name = frappe.db.get_value("PG Property", text, "name") or frappe.db.get_value(
			"PG Property", {"property_code": text}, "name"
		)
		if not name:
			frappe.throw(_("Property '{0}' not found").format(text))
		assert_property_access(name)
		cache["property"][text] = name
	return cache["property"][text]


def _room(prop, room_no, building):
	filters = {"property": prop, "room_number": room_no}
	if building:
		b = frappe.db.get_value("PG Building", {"property": prop, "building_name": building}, "name") or (
			building if frappe.db.exists("PG Building", {"name": building, "property": prop}) else None
		)
		if not b:
			frappe.throw(_("Building '{0}' not found in {1}").format(building, prop))
		filters["building"] = b
	rooms = frappe.get_all("PG Room", filters=filters, pluck="name")
	if not rooms:
		frappe.throw(_("Room {0} not found in {1}").format(room_no, prop))
	if len(rooms) > 1:
		frappe.throw(_("Room {0} exists in more than one building; fill the Building column").format(room_no))
	return rooms[0]


def _bed(room, label):
	if label:
		bed = frappe.db.get_value("PG Bed", {"room": room, "bed_label": label}, ["name", "status"], as_dict=True)
		if not bed:
			frappe.throw(_("Bed {0} not found in this room").format(label))
		if bed.status != "Vacant":
			frappe.throw(_("Bed {0} is {1}").format(label, bed.status.lower()))
		return bed.name
	bed = frappe.db.get_value("PG Bed", {"room": room, "status": "Vacant"}, "name", order_by="bed_label asc")
	if not bed:
		frappe.throw(_("No vacant bed left in this room"))
	return bed


def _import_row(row, default_property, cache) -> dict:
	g = row.get
	full_name, mobile = _cell(g("full_name")), _cell(g("mobile"))
	if not full_name:
		frappe.throw(_("Full Name is required"))
	if not mobile:
		frappe.throw(_("Mobile is required"))
	prop = _property(g("property"), default_property, cache)
	day_based = _flag(g("stay_type"), _("Stay Type"))
	with_food = _flag(g("food"), _("Food"), default=1)

	tenant = frappe.get_doc({
		"doctype": "PG Tenant",
		"full_name": full_name,
		"mobile": mobile,
		"email": _cell(g("email")) or None,
		"gender": _select("PG Tenant", "gender", g("gender"), _("Gender")),
		"property": prop,
		"date_of_birth": _date(g("date_of_birth"), _("Date of Birth")),
		"occupation": _cell(g("occupation")) or None,
		"organization": _cell(g("organization")) or None,
		"permanent_address": _cell(g("permanent_address")) or None,
		"id_type": _select("PG Tenant", "id_type", g("id_type"), _("ID Type")),
		"id_number": _cell(g("id_number")) or None,
		"org_id_type": _select("PG Tenant", "org_id_type", g("org_id_type"), _("Office / Student ID Type")),
		"org_id_number": _cell(g("org_id_number")) or None,
		"is_day_based": day_based,
		"food_included": with_food,
		"emergency_contact_name": _cell(g("emergency_contact_name")) or None,
		"emergency_contact_phone": _cell(g("emergency_contact_phone")) or None,
		"whatsapp_opt_in": _flag(g("whatsapp_opt_in"), _("WhatsApp Opt-in"), default=1),
		"notes": _cell(g("notes")) or None,
	})
	tenant.insert()
	out = {"tenant": tenant.name, "full_name": tenant.full_name, "mobile": tenant.mobile, "property": prop}

	room_no = _cell(g("room"))
	if not room_no:
		if any(_cell(g(k)) for k in ("bed", "check_in_date")):
			frappe.throw(_("Fill the Room column to check this tenant in"))
		return out

	room = _room(prop, room_no, _cell(g("building")))
	bed = _bed(room, _cell(g("bed")))
	check_in_date = _date(g("check_in_date"), _("Check-in Date")) or getdate(today())
	due_day = _number(g("rent_due_day"), _("Rent Due Day"))
	if due_day is not None and not 1 <= cint(due_day) <= 28:
		frappe.throw(_("Rent Due Day must be between 1 and 28"))

	from pg_managment_system.api.tenant import check_in

	res = check_in(
		tenant.name,
		bed,
		check_in_date=str(check_in_date),
		monthly_rent=_number(g("monthly_rent"), _("Monthly Rent")),
		security_deposit=_number(g("security_deposit"), _("Security Deposit")),
		rent_due_day=cint(due_day) if due_day else None,
		is_day_based=day_based,
		daily_rate=_number(g("daily_rate"), _("Daily Rate")),
		food_included=with_food,
		food_charge=flt(_number(g("food_charge"), _("Food Charge"))),
		generate_invoice=0,
	)
	occ = res["data"]["occupancy"]
	out.update({
		"occupancy": occ["name"],
		"room": room_no,
		"bed": frappe.db.get_value("PG Bed", bed, "bed_label"),
		"check_in_date": str(check_in_date),
	})
	return out
