from ritmelli.features.session.state import Offer


def matching_offer(offer: Offer | None, lookup_id: int, /) -> Offer | None:
    if lookup_id <= 0 or offer is None or offer.lookup_id != lookup_id:
        return None
    return offer
