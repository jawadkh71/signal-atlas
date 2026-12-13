import re
from difflib import SequenceMatcher
from urllib.parse import urlsplit, urlunsplit
from signal_atlas.domain import Event


def canonical_url(url):
    p = urlsplit(url)
    return urlunsplit((p.scheme.lower(), p.netloc.lower(), p.path.rstrip("/"), "", ""))


def headline(title):
    title = re.sub(r"\s*[-|–]\s*(Reuters|Benzinga|AP News|Business Wire)\s*$", "", title, flags=re.I)
    return " ".join(re.findall(r"[\w.%-]+", title.lower()))


class QualityGate:
    def __init__(self, max_age_seconds=172800):
        self.seen: list[Event] = []
        self.conflicted: set[str] = set()
        self.max_age_seconds = max_age_seconds

    def inspect(self, event: Event, now):
        if event.published_at is None:
            return "publication_time_unknown"
        if event.published_at > event.received_at or event.available_at > now:
            return "future_or_unavailable_event"
        if event.verified_at is None or event.verification == "unverified":
            return "unverified"
        if (now - event.published_at).total_seconds() > self.max_age_seconds:
            return "stale_event"
        if event.verified_at < event.received_at:
            return "verification_precedes_receipt"
        if event.revision:
            return "revision_requires_review"
        self.seen = [e for e in self.seen if (now - e.available_at).total_seconds() <= 172800]
        if event.subject_key in self.conflicted:
            return "contradictory_reports"
        for old in self.seen:
            if old.event_id == event.event_id:
                return "duplicate_event"
            if event.subject_key and event.subject_key == old.subject_key:
                # Compare precise release facts. A revision is a new version, never silently merged.
                keys = {"actual", "guidance_direction", "eps_actual", "revenue_actual"}
                if any(k in old.facts and k in event.facts and old.facts[k] != event.facts[k] for k in keys):
                    self.conflicted.add(event.subject_key)
                    return "contradictory_reports"
            within = abs((event.published_at - old.published_at).total_seconds()) < 86400
            same_url = canonical_url(old.url) == canonical_url(event.url)
            similar = SequenceMatcher(None, headline(old.title), headline(event.title)).ratio() >= .91
            # Preserve numeric fact changes: they are not interchangeable duplicate headlines.
            nums_old = re.findall(r"\d+(?:\.\d+)?", old.title)
            nums_new = re.findall(r"\d+(?:\.\d+)?", event.title)
            if within and (same_url or (similar and nums_old == nums_new)):
                return "syndicated_duplicate"
        self.seen.append(event)
        return None
