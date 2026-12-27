from __future__ import annotations

import logging
from random import randint

from modules.network.contact_plans.json_reader import JsonContactPlanReader
from modules.network.contact_plans.schema import ContactPlanDocument, ContactPlanEntry

from .models import Contact

logger = logging.getLogger(__name__)


# load contact plan from JSON format.
# Accepted schemas:
# 1) {"contacts": [{"start":0,"end":10,"from":1,"to":2,"rate":1,"owlt":1}, ...]}
# 2) [{"start":0,"end":10,"from":1,"to":2,"rate":1,"owlt":1}, ...]
def cp_load(file_name: str, max_contacts: int | None = None) -> list[Contact]:
    contact_plan: list[Contact] = []
    for contact in JsonContactPlanReader().read(file_name):
        contact_plan.append(
            Contact(
                start=contact.start,
                end=contact.end,
                frm=contact.frm,
                to=contact.to,
                rate=contact.rate,
                owlt=contact.owlt,
            )
        )
        if max_contacts is not None and len(contact_plan) >= max_contacts:
            break

    logger.info("cp.load | file=%s contacts=%d", file_name, len(contact_plan))
    return contact_plan


# construct a random contact plan
def cp_random(max_contacts: int, max_nodes: int) -> list[Contact]:
    contact_plan: list[Contact] = []
    for _ in range(max_contacts):
        start = randint(0, 999)
        end = start + randint(1, 100)
        frm = randint(1, max_nodes)
        to = randint(1, max_nodes)
        while to == frm:
            to = randint(1, max_nodes)
        rate = 1
        owlt = 1
        contact_plan.append(Contact(start=start, end=end, frm=frm, to=to, rate=rate, owlt=owlt))
    return contact_plan
