"""Nothing to install since 2026-12-11.

From 2026-10-12 this copied contact_seek.py and reviewed_scene.py into the hub (hub/contact_seek.py,
hub/contact_seek_review.py) and added Arm.plan_contact_descent / Arm.descend_until_contact to hub/motion.py; the
installation01... folders are the records of those installs. Now the code lives only here: the two Arm methods load
this unit through hub.apitree.unit_module, and hub/contact_seek.py and hub/contact_seek_review.py forward to it
(a way of finding contact is a unit, not hub: docs/OPERATIONS.md, "What goes in hub/"). Copying it into hub/ again
would make the hub hold a second copy, so this only says so. Improve contact_seek.py here and promote it.
"""
import json


def main():
    print(json.dumps({"installed": False,
                      "why": "the hub loads api/contact/contact_seek itself since 2026-12-11 "
                             "(Arm.plan_contact_descent, Arm.descend_until_contact); nothing to copy into hub/"}))


if __name__ == "__main__":
    main()
