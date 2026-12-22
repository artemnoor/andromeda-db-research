"""Identify affected career pairs without fingerprinting the edition-requirement product."""
from model import choice_rules, digest, source_adapter, validate_edition


def changed_keys(previous, current):
    return {key for key in previous.keys() | current.keys() if previous.get(key) != current.get(key)}


class ProjectionIndex:
    def __init__(self, pairs, ledger, requests):
        self._targets = {}
        self._editions = {}
        self._candidates = {}
        self._requirements = ledger.requirement_dependencies()
        for edition, rows in pairs:
            validate_edition(edition)
            key = edition["id"]
            if key in self._targets:
                raise ValueError(f"duplicate career edition: {key}")
            request = requests.get(key)
            route = None
            if request is not None:
                rules = choice_rules(rows, source_adapter(rows))
                route = (request, {group: dict(rule, options=sorted(rule["options"])) for group, rule in rules.items()})
            self._targets[key] = (edition, rows, request)
            self._editions[key] = digest([{field: edition.get(field) for field in
                                          ("id", "organization", "program", "implementation", "plan", "document",
                                           "cohort", "source_sha256", "status", "compatibility")}, route])
            self._candidates.update({(key, req): fingerprint
                                     for req, fingerprint in ledger.candidate_dependencies(edition).items()})

    def target(self, key):
        return self._targets[key[0]]

    def changes_since(self, previous):
        editions, requirements = self._editions.keys(), self._requirements.keys()
        changed_editions = changed_keys(previous._editions, self._editions) & editions
        changed_requirements = changed_keys(previous._requirements, self._requirements) & requirements
        removed_editions = previous._editions.keys() - editions
        removed_requirements = previous._requirements.keys() - requirements

        recompute = {(e, r) for e in changed_editions for r in requirements}
        recompute.update((e, r) for e in editions - changed_editions for r in changed_requirements)
        recompute.update((e, r) for e, r in changed_keys(previous._candidates, self._candidates)
                         if e in editions and r in requirements)
        deleted = {(e, r) for e in removed_editions for r in previous._requirements}
        deleted.update((e, r) for e in previous._editions.keys() - removed_editions for r in removed_requirements)
        return recompute, deleted

    def pair_union_size(self, previous):
        old = len(previous._editions) * len(previous._requirements)
        new = len(self._editions) * len(self._requirements)
        common = (len(self._editions.keys() & previous._editions.keys()) *
                  len(self._requirements.keys() & previous._requirements.keys()))
        return old + new - common

    def dependency_union_size(self, previous):
        return (len(self._editions.keys() | previous._editions.keys()) +
                len(self._requirements.keys() | previous._requirements.keys()) +
                len(self._candidates.keys() | previous._candidates.keys()))
