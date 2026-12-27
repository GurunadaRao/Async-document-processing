# ruff: noqa: E501  (the procedures are prose)
"""Writes the sample procedures in this folder's `sops/`: `uv run python seed/make_sops.py`.

They are made up for the demonstration. Deadlines and escalation follow docs/spec.md.
"""

from pathlib import Path

NOTICE = (
    "Sample procedure written for the V-MAX demonstration. It is not an official document of any "
    "municipality."
)

TIMES = (
    "Time limits run from the moment the report is received: critical 4 hours, high 12 hours, "
    "medium 48 hours, low 72 hours. A question is answered within 48 hours, after an approver has "
    "checked the answer."
)
ESCALATE = (
    "A case likely to miss its time limit goes to the department head, at the latest 60 minutes "
    "before the deadline. A case still unresolved 60 minutes after the deadline goes to the "
    "commissioner. The citizen may dispute a resolution within 7 days."
)

# file name: (title, department, scope, critical, high, medium, low, steps, safety, closing, ask)
SOPS = {
    "water-pipe-burst-and-leaks": (
        "Burst water mains and pipeline leaks",
        "Water",
        "Burst mains, leaking joints, broken service pipes and damaged valves on public land.",
        "A burst main flooding a road or houses, or a leak that has cut supply to a hospital.",
        "A steady leak that lowers pressure for several streets or is eroding the road.",
        "A leaking joint or public tap that wastes water but leaves supply normal.",
        "A damp patch or minor drip with no effect on supply or traffic.",
        [
            "Confirm the exact place with a landmark and check for other reports of the same leak.",
            "For a burst, close the nearest isolation valve within 1 hour and barricade the area.",
            "Inform affected streets and arrange tanker supply if water is off for over 6 hours.",
            "Excavate, find the failed section and replace the joint, coupling or pipe length.",
            "Flush the line, restore supply and test pressure at the farthest house.",
            "Backfill, compact and ask the Roads department to restore the surface within 72 hours.",
        ],
        "Never enter a flooded trench. Check for electric cables and gas lines before digging.",
        "Record the cause, the material used, the pipe size and how long supply was off.",
        "Citizens asking when supply returns are given the expected restoration time and the "
        "tanker arrangement.",
    ),
    "water-quality-complaints": (
        "Discoloured, smelly or contaminated drinking water",
        "Water",
        "Coloured, cloudy or foul smelling tap water, and illness thought to come from it.",
        "Several households ill, or sewage visibly entering the drinking water line.",
        "Strong smell or colour from the tap in more than one house.",
        "Cloudy or discoloured water in a single house that clears after running.",
        "A general question about water testing or treatment.",
        [
            "Advise residents the same day to boil water, or stop drinking it, until cleared.",
            "Collect samples at the tap and the nearest upstream point and send them to the lab.",
            "Walk the line for a sewage cross-connection, a broken pipe in a drain or a dirty sump.",
            "Isolate and repair the fault, then flush the line until the water runs clear.",
            "Chlorinate the section and take a second sample before declaring it safe.",
            "Tell the health officer when two or more people report illness.",
        ],
        "Do not declare water safe on appearance alone; wait for the second sample result.",
        "Attach both lab results to the case record and note the source of contamination.",
        "A citizen asking how to get water tested is told how to request sampling at their tap.",
    ),
    "water-no-supply-and-low-pressure": (
        "No water supply and low pressure",
        "Water",
        "Streets or houses receiving no water, or too little, during the normal supply hours.",
        "A whole area or a hospital or school without water and no alternative source.",
        "A whole street without supply for more than one supply cycle.",
        "Low pressure affecting several houses at the usual supply hour.",
        "Low pressure on an upper floor of a single building.",
        [
            "Check the supply schedule and whether planned work explains the interruption.",
            "Visit at the ward's supply hour and measure pressure at the start and end of the street.",
            "Confirm the valve setting with the valve operator and look for a blocked valve.",
            "Test for a hidden leak and for illegal pumping from the line.",
            "Arrange tanker supply when restoration will take more than 12 hours.",
            "Restore normal pressure and confirm with at least one affected household.",
        ],
        "Operate main valves slowly to avoid water hammer and fresh bursts.",
        "Record the pressure readings before and after and the cause found.",
        "For a question about supply timings, give the ward's supply hours from the schedule.",
    ),
    "roads-potholes-and-cave-ins": (
        "Potholes, road cave-ins and damaged surfaces",
        "Roads",
        "Potholes, sunken or collapsed road surfaces, damaged speed breakers and faded markings.",
        "A collapsed road or deep cave-in where a vehicle or person could fall.",
        "A deep pothole on a main road or near a school or hospital, or one that caused a fall.",
        "A pothole on a residential lane that slows traffic.",
        "Faded markings or paint and minor surface wear.",
        [
            "Barricade a cave-in or a pothole near a school or hospital the same day.",
            "Check below a sunken surface for a broken drain or water line before filling.",
            "Cut the damaged patch to straight edges and remove loose material and water.",
            "Fill in compacted layers with bituminous mix, or concrete where the road is concrete.",
            "Main road potholes are filled within 72 hours and residential lanes within 7 days "
            "when the priority allows.",
            "Photograph the finished surface from the same spot as the report.",
        ],
        "Place warning cones and lights before work starts, and never leave a pit open overnight "
        "without a barricade.",
        "Record the area repaired, the material and the date the patch was last repaired.",
        "A citizen asking about resurfacing of a whole street is told whether it is in the annual "
        "works programme.",
    ),
    "sanitation-garbage-collection": (
        "Garbage collection and waste on public land",
        "Sanitation",
        "Missed door-to-door collection, overflowing bins, dumped waste and segregation questions.",
        "Burning waste or medical waste dumped in a public place.",
        "Waste piled for more than 3 days near homes, a school or a market.",
        "A bin that is overflowing or a single missed collection round.",
        "A question about collection days or how to separate wet and dry waste.",
        [
            "Check the collection vehicle's route and whether the round was completed.",
            "Send a vehicle and crew to lift the waste and sweep the spot.",
            "Spread disinfectant where waste has decayed or animals have gathered.",
            "Add or replace a bin where one point overflows repeatedly.",
            "For repeated dumping, put up a notice and report the source to enforcement.",
            "Confirm the next scheduled round with the ward supervisor.",
        ],
        "Crews wear gloves, boots and masks. Medical and chemical waste is never mixed with "
        "household waste.",
        "Record the quantity lifted and the reason the round was missed.",
        "Wet waste is collected daily and dry waste on the days published for the ward.",
    ),
    "sanitation-sewage-and-blocked-drains": (
        "Sewage overflow and blocked drains",
        "Sanitation",
        "Overflowing manholes, blocked storm drains, stagnant water and missing manhole covers.",
        "Sewage entering houses, or an open manhole on a road or footpath.",
        "Sewage flowing on the road or near a water supply point.",
        "A blocked drain holding stagnant water.",
        "A drain needing routine cleaning with no overflow.",
        [
            "Barricade an open manhole at once and fit a replacement cover.",
            "Clear the blockage with a jetting or suction machine.",
            "Check upstream and downstream manholes to be sure the flow is restored.",
            "Remove the silt the same day so that it does not return to the drain.",
            "Disinfect the area and treat stagnant water against mosquitoes.",
            "Tell the Water department if sewage was near a drinking water line.",
        ],
        "Nobody enters a sewer or manhole by hand. Use machines, and test for gas before any "
        "inspection.",
        "Record what blocked the line and whether the pipe needs replacement.",
        "A citizen asking for a new sewer connection is told the documents and site inspection "
        "required.",
    ),
    "electricity-street-lights": (
        "Street lights and lamp posts",
        "Electricity",
        "Lamps that are off at night or on in the day, damaged posts and exposed wiring at a post.",
        "A fallen or leaning post, or bare live wiring at the base of a post.",
        "A whole stretch of lights off, or a dark spot near a school, temple or bus stop.",
        "Several lamps off on one street.",
        "A single lamp off, or a lamp burning in daylight.",
        [
            "Note the pole number and check whether neighbouring lamps are also off.",
            "Check the feeder switch, timer and fuse before replacing a fitting.",
            "Replace the failed lamp, driver or fuse.",
            "Make safe any exposed wire and close the junction box cover.",
            "Test the light after dark or with the timer overridden.",
            "Raise a capital work request for a corroded post.",
        ],
        "Isolate the supply and test before touching. Work at height needs a ladder vehicle and "
        "two people.",
        "Record the pole number, the part replaced and the time the light was restored.",
        "A request for a new street light is surveyed for spacing and added to the works list.",
    ),
    "electricity-hanging-and-fallen-wires": (
        "Hanging, fallen and sparking power lines",
        "Electricity",
        "Low hanging or snapped cables, sparking transformers and damaged electrical boxes.",
        "A fallen or sparking live wire, or a wire touching a footpath, gate or water.",
        "A low hanging cable over a road or footpath that is not yet touching anything.",
        "A damaged box cover or a tree touching the lines.",
        "A question about shifting a pole or line.",
        [
            "Treat every fallen wire as live and ask for the feeder to be switched off.",
            "Barricade the spot and keep people at least 10 metres away.",
            "Call the electricity distribution company when the line is theirs.",
            "Re-tension, insulate or replace the cable after isolation.",
            "Trim branches that touch or may touch the line.",
            "Restore supply only after the crew confirms the area is clear.",
        ],
        "No one approaches a fallen wire until isolation is confirmed. Water near the wire is as "
        "dangerous as the wire.",
        "Record the time the feeder was isolated and restored and the cause of the failure.",
        "A power cut across a colony is passed to the distribution company and the citizen is told.",
    ),
    "general-animals-trees-and-public-toilets": (
        "Dead animals, fallen trees, stray animals and public toilets",
        "Other",
        "Civic complaints that belong to no single engineering department.",
        "A fallen tree blocking an ambulance route or resting on a building or power line.",
        "A dead animal near homes, or an aggressive animal that has bitten someone.",
        "A public toilet that is dirty, locked or without water.",
        "A question about licences, certificates or office procedure.",
        [
            "Remove a dead animal the same day and disinfect the spot.",
            "Clear a fallen tree, coordinating with Electricity if lines are involved.",
            "Report biting or sick strays to the veterinary team for capture and vaccination.",
            "Clean and restock a public toilet and fix the lock, light or water supply.",
            "Route a complaint that needs an engineering team to that department.",
            "Tell the citizen which office handles certificates and licences.",
        ],
        "Staff do not handle animals bare handed. A tree touching a wire waits for isolation.",
        "Record which team attended and what was done.",
        "A correction to a birth or death certificate is made by the registration office on an "
        "application with proof.",
    ),
    "general-grievance-handling": (
        "How a grievance is received, worked and closed",
        "Other",
        "Every complaint and question filed through V-MAX, for citizens and staff.",
        "Immediate danger to life, such as a live wire or an open manhole.",
        "A failure of an essential service affecting many people.",
        "An ordinary fault affecting a street or a household.",
        "A minor matter with no risk and no loss of service.",
        [
            "The citizen files a problem or a question with the ward and a short description.",
            "A very similar report nearby joins the open case instead of making a new one.",
            "The case is given a department and a priority, which sets the time limit.",
            "An officer of that department starts the work and records the resolution.",
            "The citizen is notified, then rates the fix or disputes it once.",
            "A commissioner may reassign a case or split reports that were wrongly joined.",
        ],
        "Never put phone numbers, email addresses or other personal details in a resolution note.",
        "A resolution says what was done, where and when, in plain words.",
        "Citizens can check the status of their case at any time by signing in.",
    ),
}


def main() -> None:
    folder = Path(__file__).with_name("sops")
    for name, sop in SOPS.items():
        title, department, scope, critical, high, medium, low, steps, safety, closing, ask = sop
        numbered = "\n".join(f"{n}. {step}" for n, step in enumerate(steps, 1))
        text = f"""# {title}

{NOTICE}

Department: {department}

## Scope
{scope}

## How urgent it is
Critical: {critical}
High: {high}
Medium: {medium}
Low: {low}

## Time limits
{TIMES}

## Steps
{numbered}

## Safety
{safety}

## Closing the case
{closing}

## Questions from citizens
{ask}

## Escalation
{ESCALATE}
"""
        (folder / f"{name}.md").write_text(text, encoding="utf-8", newline="\n")
    print(f"wrote {len(SOPS)} procedures to {folder}")


if __name__ == "__main__":
    main()
