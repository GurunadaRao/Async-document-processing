"""The one list of departments. The database check constraint must match it."""

DEPARTMENTS = ("Water", "Roads", "Sanitation", "Electricity", "Other")
UNASSIGNED = "Unassigned"  # a case nobody has routed yet; never a person's department
