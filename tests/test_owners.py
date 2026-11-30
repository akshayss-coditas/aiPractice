from src.models import ActionItemCandidate, ItemStatus, OwnerResolution, OwnerRole, OwnerType, SurfaceForm
from src.owners import overall_owner_resolution, resolve_owners_for_candidate

Q4_OFFSITE_ATTENDEES = [
    "Priya Nair", "Rahul Mehta", "Anita Desai", "Sam Okafor", "Meera Iyer",
    "Karan Joshi", "Lena Fischer", "Priya Shah", "Rahul Verma",
]


def candidate(raw_text: str, owner_tokens=None) -> ActionItemCandidate:
    return ActionItemCandidate(
        raw_text=raw_text,
        surface_form=SurfaceForm.CHECKBOX,
        status=ItemStatus.OPEN,
        note_id="n-test",
        line_no=1,
        owner_tokens=owner_tokens or [],
    )


def test_single_attendee_match_resolves_to_canonical_person():
    owners = resolve_owners_for_candidate(
        candidate("Meera to finalise the Q4 sales targets by Oct 3rd"), Q4_OFFSITE_ATTENDEES
    )

    assert len(owners) == 1
    assert owners[0].owner_type == OwnerType.PERSON
    assert owners[0].person_id == "Meera Iyer"
    assert overall_owner_resolution(owners) == OwnerResolution.RESOLVED


def test_ambiguous_first_name_across_two_attendees_is_flagged_for_review():
    owners = resolve_owners_for_candidate(
        candidate("Priya to own the hiring plan for the two QA roles"), Q4_OFFSITE_ATTENDEES
    )

    assert len(owners) == 1
    assert owners[0].person_id is None
    assert set(owners[0].candidates) == {"Priya Nair", "Priya Shah"}
    assert overall_owner_resolution(owners) == OwnerResolution.AMBIGUOUS


def test_ambiguous_rahul_across_two_attendees_is_flagged_for_review():
    owners = resolve_owners_for_candidate(
        candidate("Rahul to prepare the architecture overview by Friday"), Q4_OFFSITE_ATTENDEES
    )

    assert overall_owner_resolution(owners) == OwnerResolution.AMBIGUOUS
    assert set(owners[0].candidates) == {"Rahul Mehta", "Rahul Verma"}


def test_ampersand_joint_ownership_produces_two_co_owners():
    owners = resolve_owners_for_candidate(
        candidate("Anita & Rahul to agree on the component API by Wednesday"), Q4_OFFSITE_ATTENDEES
    )

    assert len(owners) == 2
    assert all(o.role == OwnerRole.CO_OWNER for o in owners)
    names = {o.person_id or o.raw_token for o in owners}
    assert "Anita Desai" in names
    # "Rahul" alone is ambiguous between Rahul Mehta / Rahul Verma
    rahul_owner = next(o for o in owners if o.raw_token == "Rahul")
    assert set(rahul_owner.candidates) == {"Rahul Mehta", "Rahul Verma"}


def test_with_parenthetical_produces_primary_and_co_owner():
    owners = resolve_owners_for_candidate(
        candidate("Lena (with Priya) to collect user feedback on the prototype by 2026-09-25"),
        Q4_OFFSITE_ATTENDEES,
    )

    primary = next(o for o in owners if o.role == OwnerRole.PRIMARY)
    co_owner = next(o for o in owners if o.role == OwnerRole.CO_OWNER)
    assert primary.person_id == "Lena Fischer"
    assert co_owner.raw_token == "Priya"
    assert set(co_owner.candidates) == {"Priya Nair", "Priya Shah"}


def test_everyone_and_tbd_are_group_and_unassigned():
    everyone_owners = resolve_owners_for_candidate(
        candidate("Everyone to submit their Q4 goals by 7 Oct"), Q4_OFFSITE_ATTENDEES
    )
    tbd_owners = resolve_owners_for_candidate(
        candidate("TBD to write the design-system changelog"), []
    )

    assert everyone_owners[0].owner_type == OwnerType.GROUP
    assert tbd_owners[0].owner_type == OwnerType.UNASSIGNED


def test_mention_style_owner_resolves_like_a_plain_name():
    owners = resolve_owners_for_candidate(
        candidate("@anita: audit colour contrast on the dashboard by Mon"),
        ["Anita Desai", "Rahul Mehta", "Priya Nair", "Lena Fischer"],
    )

    assert owners[0].owner_type == OwnerType.PERSON
    assert owners[0].person_id == "Anita Desai"
    assert overall_owner_resolution(owners) == OwnerResolution.RESOLVED
