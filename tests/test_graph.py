"""The graph of hypotheses, tests and evidence, and the check for a hypothesis that is already recorded."""
import hashlib
import json
import os
import unittest
from types import SimpleNamespace
from unittest import mock

from test_integrity import Base
from burhan import graph
from burhan.core import Run

# Pairs of hypotheses, written before the detector. `paraphrase` and `near` say the same thing twice; the
# other kinds do not. `held_out` splits every kind in two by the hash of the pair, so nobody chose the halves.
PAIRS = {
    "paraphrase": [
        ("Dropout improves the test accuracy of small networks", "Small networks generalise better when dropout is used"),
        ("Regular exercise lowers blood pressure in older adults", "Older people who work out often have reduced blood pressure"),
        ("The cache makes page loads faster", "Page loading speeds up once caching is turned on"),
        ("Raising the minimum wage reduces youth employment", "Fewer young people have jobs when the wage floor goes up"),
        ("Median of means has a smaller error than the plain average on heavy tails",
         "On heavy tailed data the ordinary average has a larger error than median of means"),
        ("Bilingual children switch between tasks more quickly", "Children who speak two languages are faster at changing tasks"),
        ("Soil with more fungi stores more carbon", "Carbon storage increases with the amount of fungi in the soil"),
        ("Code review catches more defects than unit testing", "Unit tests find fewer bugs than reviewing the code does"),
        ("Sleep loss impairs working memory", "Working memory gets worse after too little sleep"),
        ("Warmer oceans make hurricanes stronger", "Hurricane intensity rises with sea temperature"),
        ("Smaller classes raise reading scores", "Pupils read better when there are fewer of them in a class"),
        ("Copper doping increases the conductivity of the film", "The film conducts better after copper is added"),
        ("Aspirin prevents second heart attacks", "Taking aspirin lowers the risk of another heart attack"),
        ("The new tokenizer needs fewer tokens for Arabic text", "Arabic text is encoded in a smaller number of tokens by the new tokenizer"),
        ("Interest rate cuts push house prices up", "House prices climb after central banks lower interest rates"),
        ("Bees visit blue flowers more often than red ones", "Red flowers are visited by bees less often than blue flowers"),
        ("Pair programming slows delivery", "Teams that program in pairs take longer to ship"),
        ("Longer context windows do not improve answer quality", "Answer quality is no better with a longer context window"),
        ("Vitamin D supplements reduce fractures in the elderly", "Elderly people break fewer bones when given vitamin D"),
        ("Annealing at high temperature removes the grain defects", "Grain defects disappear after high temperature annealing"),
    ],
    "near": [
        ("Weight decay reduces overfitting in wide networks", "Weight decay reduces the overfitting of wide networks"),
        ("Coffee increases alertness in tired drivers", "Coffee raises alertness in tired drivers"),
        ("The index makes range queries faster", "The index makes the range queries faster."),
        ("A carbon tax lowers emissions from power plants", "Carbon taxes lower the emissions of power plants"),
        ("Early stopping gives lower test error than weight decay", "Early stopping has a lower test error than weight decay"),
        ("Children who read daily have larger vocabularies", "Children that read every day have larger vocabularies"),
        ("Nitrogen fertiliser increases maize yield on sandy soil", "Nitrogen fertilizer increases the yield of maize on sandy soils"),
        ("Static typing reduces production bugs", "Static types reduce bugs in production"),
        ("Blue light in the evening delays sleep onset", "Evening blue light delays the onset of sleep"),
        ("Glacier melt speeds up when black carbon settles on the ice", "Glacier melting speeds up when black carbon settles on ice"),
        ("Homework improves maths grades in secondary school", "Homework improves math grades in secondary schools"),
        ("The alloy resists corrosion better in salt water", "In salt water, the alloy resists corrosion better"),
        ("Statins cut the risk of stroke", "Statins reduce the risk of stroke"),
        ("Character models handle spelling errors better than word models",
         "Character models handle spelling mistakes better than word models"),
        ("Import tariffs raise consumer prices", "Import tariffs increase consumer prices"),
        ("Wolves reduce deer numbers in the valley", "Wolves reduce the number of deer in the valley"),
        ("Feature flags shorten the time to recover from a failure", "Feature flags shorten recovery time after a failure"),
        ("Chain of thought prompts improve arithmetic accuracy", "Chain-of-thought prompting improves arithmetic accuracy"),
        ("Zinc shortens the common cold", "Zinc shortens common colds"),
        ("The coating lowers friction at high speed", "The coating reduces friction at high speeds"),
    ],
    "opposite": [
        ("Batch normalisation raises the final accuracy", "Batch normalisation lowers the final accuracy"),
        ("Salt intake increases blood pressure", "Salt intake decreases blood pressure"),
        ("The new scheduler makes builds faster", "The new scheduler makes builds slower"),
        ("Rent control increases the supply of housing", "Rent control reduces the supply of housing"),
        ("The trimmed mean is more accurate than the median on skewed data",
         "The trimmed mean is less accurate than the median on skewed data"),
        ("Background music helps students concentrate", "Background music does not help students concentrate"),
        ("Tilling the field improves water retention", "Tilling the field worsens water retention"),
        ("Microservices reduce the number of outages", "Microservices increase the number of outages"),
        ("Napping improves recall in the afternoon", "Napping harms recall in the afternoon"),
        ("Ocean acidity slows coral growth", "Ocean acidity speeds up coral growth"),
        ("Praise motivates pupils to try harder tasks", "Praise never motivates pupils to try harder tasks"),
        ("Adding silver strengthens the joint", "Adding silver weakens the joint"),
        ("The vaccine prevents infection in infants", "The vaccine fails to prevent infection in infants"),
        ("Subword units help translation of rare words", "Subword units hurt translation of rare words"),
        ("Remote work raises output per hour", "Remote work cuts output per hour"),
        ("Hedgerows support more bird species", "Hedgerows support fewer bird species"),
        ("Test driven development shortens the debugging phase", "Test driven development lengthens the debugging phase"),
        ("Synthetic data is useful for pretraining", "Synthetic data is useless for pretraining"),
        ("Garlic has an effect on cholesterol", "Garlic has no effect on cholesterol"),
        ("The film expands when heated", "The film shrinks when heated"),
    ],
    "swapped": [
        ("Random forests beat gradient boosting on small tables", "Gradient boosting beats random forests on small tables"),
        ("Stress causes insomnia", "Insomnia causes stress"),
        ("The hash join is faster than the merge join", "The merge join is faster than the hash join"),
        ("Inflation drives wage growth", "Wage growth drives inflation"),
        ("The median is more robust than the trimmed mean", "The trimmed mean is more robust than the median"),
        ("Reading ability predicts vocabulary size", "Vocabulary size predicts reading ability"),
        ("Soil moisture controls microbial activity", "Microbial activity controls soil moisture"),
        ("Rust programs use less memory than Go programs", "Go programs use less memory than Rust programs"),
        ("Anxiety leads to poor sleep", "Poor sleep leads to anxiety"),
        ("Cloud cover drives surface temperature", "Surface temperature drives cloud cover"),
        ("Teacher pay determines school quality", "School quality determines teacher pay"),
        ("Nickel corrodes more slowly than iron", "Iron corrodes more slowly than nickel"),
        ("Ibuprofen relieves headaches better than paracetamol", "Paracetamol relieves headaches better than ibuprofen"),
        ("Syntax emerges before morphology in child speech", "Morphology emerges before syntax in child speech"),
        ("Exports follow investment", "Investment follows exports"),
        ("Foxes limit the rabbit population more than owls do", "Owls limit the rabbit population more than foxes do"),
        ("Queue depth triggers retries", "Retries trigger queue depth"),
        ("Transformers outperform recurrent networks on long documents",
         "Recurrent networks outperform transformers on long documents"),
        ("Obesity increases the risk of depression", "Depression increases the risk of obesity"),
        ("Grain size determines hardness", "Hardness determines grain size"),
    ],
    "number": [
        ("Pruning removes 50% of the weights with no loss of accuracy", "Pruning removes 90% of the weights with no loss of accuracy"),
        ("A dose of 10 mg lowers fever within an hour", "A dose of 40 mg lowers fever within an hour"),
        ("The proxy adds less than 5 ms to each request", "The proxy adds less than 5 s to each request"),
        ("A 1% rate rise lowers borrowing by a tenth", "A 3% rate rise lowers borrowing by a tenth"),
        ("Splitting the data into 8 blocks halves the error", "Splitting the data into 64 blocks halves the error"),
        ("Ten minutes of phonics a day improves reading", "Thirty minutes of phonics a day improves reading"),
        ("Plots with 3 species resist drought", "Plots with 12 species resist drought"),
        ("Test suites under 10 minutes are run before every commit", "Test suites under 30 minutes are run before every commit"),
        ("Eight hours of sleep restores reaction time", "Six hours of sleep restores reaction time"),
        ("Sea level rises 3 mm per year on this coast", "Sea level rises 3 cm per year on this coast"),
        ("Classes of 15 pupils score higher than the national average", "Classes of 25 pupils score higher than the national average"),
        ("The sample becomes superconducting at 90 K", "The sample becomes superconducting at 9 K"),
        ("Two doses protect for a year", "One dose protects for a year"),
        ("A vocabulary of 8000 pieces is enough for Turkish", "A vocabulary of 32000 pieces is enough for Turkish"),
        ("A 20% subsidy doubles solar installations", "A 5% subsidy doubles solar installations"),
        ("Fields left fallow for 2 years recover their nitrogen", "Fields left fallow for 7 years recover their nitrogen"),
        ("The gain holds with 1000 training examples", "The gain holds with 100 training examples"),
        ("The queue is stable at 200 requests per second", "The queue is stable at 200 requests per minute"),
        ("Walking 5 km a day reduces blood sugar", "Walking 5 miles a day reduces blood sugar"),
        ("The bond survives 1e6 load cycles", "The bond survives 1e4 load cycles"),
    ],
    "topic": [
        ("Dropout improves accuracy on image data", "Dropout improves training speed on image data"),
        ("Exercise lowers blood pressure in older adults", "Exercise lowers body weight in older adults"),
        ("The cache makes page loads faster", "The cache makes deployments more fragile"),
        ("Immigration raises average wages", "Automation raises average wages"),
        ("Median of means is robust to outliers", "Median of means needs more samples than the average"),
        ("Bilingual children switch tasks faster", "Bilingual children learn to read later"),
        ("Earthworms increase the nitrogen in clay soil", "Fungi increase the nitrogen in clay soil"),
        ("Code review reduces defects in large teams", "Code review spreads knowledge in large teams"),
        ("Sleep loss impairs working memory", "Sleep loss impairs the immune response"),
        ("Hurricanes reach land more often in warm years", "Hurricanes form farther north in warm years"),
        ("Smaller classes raise reading scores", "Smaller classes raise teacher satisfaction"),
        ("Copper doping increases the conductivity of the film", "Copper doping increases the transparency of the film"),
        ("Aspirin lowers fever in children", "Ibuprofen lowers fever in children"),
        ("The tokenizer splits Arabic roots correctly", "The tokenizer splits Turkish suffixes correctly"),
        ("Interest rate cuts raise house prices", "Interest rate cuts raise share prices"),
        ("Bees prefer blue flowers in the morning", "Bees prefer scented flowers in the morning"),
        ("Pair programming helps new team members", "Pair programming helps with hard bugs"),
        ("Longer prompts improve answers on GSM8K", "Longer prompts improve answers on HumanEval"),
        ("Vitamin D reduces fractures in the elderly", "Vitamin D reduces depression in the elderly"),
        ("Annealing removes grain defects in steel", "Annealing removes grain defects in aluminium"),
    ],
    "unrelated": [
        ("Learning rate warmup stabilises training", "River otters return when the water is clean"),
        ("Statins cut the risk of stroke", "Lazy loading shrinks the first page"),
        ("The index makes range queries faster", "Bilingual children switch tasks faster"),
        ("A carbon tax lowers emissions from power plants", "Zinc shortens the common cold"),
        ("Heavy tails break the sample mean", "Feature flags shorten recovery after a failure"),
        ("Homework improves maths grades", "Nickel corrodes more slowly than iron"),
        ("Fertiliser increases maize yield", "Praise motivates pupils to try harder tasks"),
        ("Static typing reduces production bugs", "Warmer oceans make hurricanes stronger"),
        ("Napping improves recall in the afternoon", "Rent control reduces the supply of housing"),
        ("Black carbon speeds up glacier melt", "Beam search improves translation quality"),
        ("Phonics improves early reading", "The coating lowers friction at high speed"),
        ("Grain size determines hardness", "Remote work raises output per hour"),
        ("The vaccine prevents infection in infants", "Quantisation reduces model size"),
        ("Subword units help translation of rare words", "Wolves reduce deer numbers in the valley"),
        ("Import tariffs raise consumer prices", "Blue light delays sleep onset"),
        ("Owls hunt more in moonlight", "A retry budget prevents cascading failures"),
        ("Integration tests catch configuration errors", "Garlic lowers cholesterol"),
        ("Self consistency improves reasoning accuracy", "Hedgerows support more bird species"),
        ("Fasting improves insulin sensitivity", "Gradient clipping prevents divergence"),
        ("Thin films crack under thermal stress", "Vocabulary size predicts reading ability"),
    ],
}
DUPLICATES = ("paraphrase", "near")


def held_out(kind):
    """The half of a kind that nobody tuned on."""
    return sorted(PAIRS[kind], key=lambda pair: hashlib.sha256("|".join(pair).encode()).hexdigest())[len(PAIRS[kind]) // 2:]


def tuning(kind):
    return [pair for pair in PAIRS[kind] if pair not in held_out(kind)]


def called(kind, pairs):
    """How many of these pairs the comparison calls close, and how many it names for what they are."""
    found = [graph.compare(*p) for p in pairs]
    right = {"opposite": lambda r: r[0] == "opposite", "swapped": lambda r: "swapped" in r[2],
             "number": lambda r: r[0] == "differs in" and "swapped" not in r[2],
             "paraphrase": lambda r: r[0] == "close", "near": lambda r: r[0] == "close"}.get(kind, lambda r: r[0] != "close")
    return sum(r[0] == "close" for r in found), sum(map(right, found))


class Pairs(unittest.TestCase):
    def test_every_kind_is_split_into_equal_halves(self):
        for kind, pairs in PAIRS.items():
            self.assertEqual(len(set(pairs)), len(pairs), kind)
            self.assertEqual(len(held_out(kind)), len(tuning(kind)), kind)
        self.assertGreaterEqual(sum(map(len, PAIRS.values())), 80)

    def test_the_half_nobody_tuned_on(self):
        """docs/cli.md states these numbers. They are from one run at commit 9b00a80, before any change that
        could have used them. That run named 9 of the 10 swapped pairs as swapped; the tenth, an error in how
        names are compared, was put right afterwards."""
        self.assertEqual({k: called(k, held_out(k)) for k in PAIRS},
                         {"paraphrase": (5, 5), "near": (10, 10), "opposite": (0, 10), "swapped": (0, 10),
                          "number": (0, 10), "topic": (0, 10), "unrelated": (0, 10)})

    def test_the_half_it_was_tuned_on(self):
        self.assertEqual({k: called(k, tuning(k)) for k in PAIRS},
                         {"paraphrase": (5, 5), "near": (9, 9), "opposite": (0, 10), "swapped": (0, 10),
                          "number": (0, 10), "topic": (0, 10), "unrelated": (0, 10)})


class Compare(unittest.TestCase):
    def says(self, relation, *pairs, detail=""):
        for pair in pairs:
            for one, two in (pair, pair[::-1]):
                r = graph.compare(one, two)
                self.assertEqual(r[0], relation, (one, two, r))
                for word in detail.split():
                    self.assertIn(word, r[2])

    def test_the_same_thing_said_the_other_way_round_is_close(self):
        self.says("close", ("A is faster than B", "B is slower than A"), ("A beats B", "B loses to A"),
                  ("A beats B", "A is better than B"), ("Stress causes insomnia", "Insomnia is caused by stress"),
                  ("Stress raises insomnia", "Insomnia rises with stress"), ("Height correlates with weight", "Weight correlates with height"),
                  ("Tests and reviews reduce bugs", "Reviews and tests reduce bugs"))

    def test_small_changes_of_form_do_not_hide_a_duplicate(self):
        self.says("close", ("Weight Decay Reduces Overfitting", "weight decay reduces overfitting."),
                  ("The drug doesn't help adults", "The drug does NOT help adults"), ("It is better", "It is better"),
                  ("The proxy adds under 5 milliseconds to each call", "The proxy adds less than 5ms to each call"),
                  ("Exercise lowers blood pressure", "Exercise lowers blood pressure in older adults"))

    def test_opposites_are_named(self):
        self.says("opposite", ("The drug helps adults", "The drug does NOT help adults"), ("It is better", "It is worse"),
                  ("The model is stable under noise", "The model is unstable under noise"),
                  ("The dye is harmless to fish", "The dye is harmful to fish"), ("Sleep affects memory", "Sleep has no effect on memory"),
                  ("Dose raises risk and lowers cost", "Dose lowers risk and raises cost"))

    def test_other_numbers_names_and_sides_are_named(self):
        self.says("differs in", ("A beats B", "B beats A"), detail="swapped")
        self.says("differs in", ("The film melts at -3 C", "The film melts at 3 C"), detail="-3")
        self.says("differs in", ("The proxy adds < 5 ms", "The proxy adds > 5 ms"), detail="under over")
        self.says("differs in", ("Longer prompts help on GSM8K and on short tasks", "On short tasks and on MMLU, longer prompts help"), detail="GSM8K MMLU")
        self.says("differs in", ("At 1000 draws the median has a lower error than the sample mean on heavy tails",
                                 "At 1000 draws the median has a lower error than the trimmed mean on heavy tails"), detail="sample trimmed")

    def test_text_the_word_lists_do_not_know_is_still_compared(self):
        same = "\u062f\u0648\u0627 \u0628\u062e\u0627\u0631 \u06a9\u0645 \u06a9\u0631\u062a\u06cc \u06c1\u06d2"
        self.says("close", (same, same), ("?", "?"))
        self.says("other", (same, "Zinc shortens colds"), ("", "Zinc shortens colds"))


class Standing(unittest.TestCase):
    def stands(self, results, late=(), **more):
        """The standing of H1 when these tests are linked to it and came out like this."""
        state = {"hypotheses": [{"id": "H1", "text": "x"}], "verdicts": {t: {"result": r} for t, r in results.items() if r},
                 "links": [{"from": t, "relation": "tests", "to": "H1", **({"after_result": True} if t in late else {})} for t in results]}
        with mock.patch.object(graph.integrity, "stale_verdicts", return_value=more.get("stale", {})):
            return graph.standings(SimpleNamespace(state=state))["H1"][0]

    def test_each_kind_of_test_speaks_in_its_own_way(self):
        for want, results in (
                ("open", {}), ("open", {"S1": None}), ("open", {"S1": "pass", "K1": None}),
                ("supported", {"S1": "pass"}), ("supported", {"S1": "pass", "K1": "pass", "M1": "pass", "P1": "pass"}),
                ("supported", {"P1": "pass"}),
                ("open", {"K1": "pass"}), ("open", {"K1": "pass", "M1": "pass"}),       # alive is not supported
                ("refuted", {"S1": "pass", "K1": "fail"}), ("refuted", {"S1": None, "K1": "fail"}),
                ("mixed", {"S1": "pass", "M1": "fail"}), ("mixed", {"S1": "fail", "K1": "pass"}), ("mixed", {"S1": "pass", "P1": "fail"})):
            self.assertEqual(self.stands(results), want, results)

    def test_an_out_of_date_verdict_makes_it_stale_unless_another_kill_test_fired(self):
        self.assertEqual(self.stands({"S1": "pass", "K1": "pass"}, stale={"K1": ["E1"]}), "stale")
        self.assertEqual(self.stands({"S1": "pass", "K1": "fail"}, stale={"K1": ["E1"]}), "stale")
        self.assertEqual(self.stands({"S1": "pass", "K1": "fail"}, stale={"S1": ["E1"]}), "refuted")
        self.assertEqual(self.stands({"S1": "pass"}, stale={"M1": ["T3"]}), "supported")

    def test_a_link_made_after_the_result_counts_against_and_never_for(self):
        self.assertEqual(self.stands({"S1": "pass"}, late=["S1"]), "open")
        self.assertEqual(self.stands({"S1": "pass", "P1": "pass"}, late=["S1"]), "supported")
        self.assertEqual(self.stands({"S1": "pass", "K1": "fail"}, late=["K1"]), "refuted")


class Graph(Base):
    def hyp(self, text, *more):
        self.b("hypothesis", "add", text, *more, ok=True)

    def link(self, *words, ok=True):
        return self.b("link", *words, ok=ok)

    def graph(self):
        return json.loads(self.b("graph", "--json", ok=True).stdout)

    def standing(self, name):
        return next(n["standing"] for n in self.graph()["nodes"] if n["id"] == "hypothesis:" + name)

    def judged(self, *links, retired=(), hyps=("B is better", "A tax is worse", "The runtime stays")):
        """A run that is judged and claimed, with these links on record from before its evaluation."""
        self.to_verdicts()
        self.set_state(lambda st: st.update(
            hypotheses=[{"id": "H%d" % i, "text": t, "time": "", **({"retired": {"time": "", "reason": "dropped"}} if "H%d" % i in retired else {})}
                        for i, t in enumerate(hyps, 1)],
            links=[dict(zip(("from", "relation", "to"), l.split()), time="") for l in links]))
        self.claim()

    def test_a_run_without_hypotheses_is_checked_as_before(self):
        self.to_verdicts()
        self.claim()
        lines = [l for l in self.b("check", ok=True).stdout.splitlines() if not l.startswith("warn  no rule decided")]
        self.assertEqual(lines, ["PASS  every machine check holds. Status on the claim: claimed"])
        self.assertEqual(graph.problems(Run(self.dir)), [])
        self.assertIn("no hypothesis is recorded", self.b("graph", ok=True).stdout)

    def test_from_the_first_hypothesis_to_a_supported_claim(self):
        self.ready()
        self.hyp("B has a lower error than A")
        self.hyp("The change leaves the runtime alone")
        for words in ("S1 tests H1", "K1 tests H1", "P1 tests H1", "M1 tests H2"):      # before the freeze, from the draft card
            self.link(*words.split())
        self.b("freeze", ok=True)
        self.assertEqual(self.standing("H1"), "open")
        self.b("eval", ok=True)
        for key, more in (("E1", ("--source", "results.json#a")), ("E2", ("--source", "results.json#b")),
                          ("E3", ("--expr", "100 * (1 - E2 / E1)")), ("T1", ("--source", "results.json#ta")),
                          ("T2", ("--source", "results.json#tb")), ("T3", ("--expr", "100 * (T2 / T1 - 1)"))):
            self.b("evidence", "add", key, *more, ok=True)
        self.judge()
        self.assertEqual((self.standing("H1"), self.standing("H2")), ("supported", "mixed"))
        self.claim()
        self.b("check", ok=True)
        links = {(l["from"], l["relation"], l["to"]) for l in self.graph()["links"] if l["derived"]}
        self.assertLessEqual({("evidence:E3", "measures", "test:S1"), ("evidence:E3", "computed_from", "evidence:E1"),
                              ("claim:claim", "rests_on", "test:K1")}, links)
        self.assertEqual({k for k in self.state if k in ("hypotheses", "links")}, {"hypotheses", "links"})
        self.assertNotIn("standing", json.dumps(self.state))
        self.edit("results.json", "1.5", "1.4")         # the same stale logic as the verdicts
        self.assertEqual(self.standing("H1"), "stale")
        self.b("graph", ok=True)

    def test_a_hypothesis_made_up_after_the_result_is_not_supported_by_it(self):
        self.to_verdicts()
        self.hyp("B has a lower error than A")
        self.assertIn("not for it", self.link("S1", "tests", "H1").stdout)
        self.assertEqual(self.standing("H1"), "open")

    def test_only_allowed_pairs_are_linked(self):
        self.ready()
        self.hyp("B is better")
        self.hyp("The runtime stays")
        self.b("assume", "add", "the clock is right", ok=True)
        self.b("source", "add", "https://example.org/a", ok=True)
        for words in ("H1 assumes A1", "https://example.org/a informs H1", "H2 refines H1", "H1 competes_with H2"):
            self.link(*words.split())
        for words, says in (("H1 tests H2", "H1 is a hypothesis"), ("S9 tests H1", "no test S9"), ("S1 tests H9", "no hypothesis H9"),
                            ("A1 assumes H1", "A1 is an assumption"), ("https://example.org/b informs H1", "no source"),
                            ("S1 proves H1", "not a link"), ("E1 measures S1", "not typed"), ("claim rests_on S1", "not typed"),
                            ("H1 refines H1", "itself"), ("H1 refines H2", "circle"), ("H2 competes_with H1", "already recorded"),
                            ("H2 replaces H1", "Retire it first")):
            self.fails("link", *words.split(), says=says)

    def test_a_longer_circle_is_refused(self):
        self.ready()
        for t in ("B is better", "The runtime stays", "Zinc shortens colds"):
            self.hyp(t)
        self.link("H1", "refines", "H2")
        self.link("H2", "refines", "H3")
        self.fails("link", "H3", "refines", "H1", says="circle")
        self.link("H3", "competes_with", "H1")

    def test_a_retired_hypothesis_stays_on_record(self):
        self.ready()
        self.hyp("B is better")
        self.hyp("Zinc shortens colds")
        self.fails("hypothesis", "retire", "H1", says="--reason")
        self.fails("hypothesis", "retire", "H7", says="no hypothesis with id H7")
        self.b("hypothesis", "retire", "H1", "--reason", "too vague", ok=True)
        self.fails("hypothesis", "retire", "H1", "--reason", "again", says="already retired")
        self.link("H2", "replaces", "H1")
        self.assertEqual(self.state["hypotheses"][0]["retired"]["reason"], "too vague")
        self.assertIn('"hypothesis_retired"', (self.dir / ".burhan" / "log.jsonl").read_text())
        self.fails("hypothesis", "add", "B is better", says="retired: too vague")

    def test_a_link_can_be_taken_away_until_the_evaluation(self):
        self.ready()
        self.hyp("B is better")
        self.link("K1", "tests", "H1")
        self.fails("link", "K1", "tests", "H1", "--remove", says="--reason")
        self.link("K1", "tests", "H1", "--remove", "--reason", "wrong id")
        self.assertEqual(self.state["links"][0]["removed"]["reason"], "wrong id")
        self.fails("link", "K1", "tests", "H1", "--remove", "--reason", "x", says="no link")
        self.link("K1", "tests", "H1")
        self.b("freeze", ok=True)
        self.b("eval", ok=True)
        self.fails("link", "K1", "tests", "H1", "--remove", "--reason", "it fired", says="stays on record")

    ALL = ("S1 tests H1", "K1 tests H1", "P1 tests H1", "M1 tests H3")

    def test_a_claim_may_not_rest_on_a_refuted_or_retired_hypothesis(self):
        self.judged(*self.ALL)
        self.b("check", ok=True)
        self.judged(*self.ALL, retired=["H1"])
        self.fails("check", says="rests on S1, a test of H1, which was retired: dropped")
        self.judged("S1 tests H1", "K1 tests H1", "P1 tests H1", "M1 tests H1")
        self.set_state(lambda st: st["verdicts"]["K1"].update(result="fail"))
        self.fails("check", says="rests on S1, a test of H1, which is refuted: K1 fired")
        self.b("promote", "claimed", ok=False)

    def test_a_test_shared_with_a_standing_hypothesis_may_carry_the_claim(self):
        self.judged(*self.ALL, "S1 tests H2", "K1 tests H2", retired=["H1"])
        self.b("check", ok=True)
        self.set_state(lambda st: [l.update(after_result=True) for l in st["links"] if l["to"] == "H2"])
        self.fails("check", says="which was retired")       # not when that link came after the result

    def test_a_test_nobody_linked_is_an_error(self):
        self.judged("S1 tests H1", "P1 tests H1", "M1 tests H3")
        self.fails("check", says="no hypothesis is linked to K1")

    def test_a_link_to_something_gone_is_an_error(self):
        self.judged(*self.ALL, "H1 assumes A4", "S9 tests H1")
        r = self.fails("check", says="'H1 assumes A4' points to A4")
        self.assertIn("'S9 tests H1' points to S9", r.stdout)
        self.link("S9", "tests", "H1", "--remove", "--reason", "gone from the card")
        self.link("H1", "assumes", "A4", "--remove", "--reason", "never logged")
        self.claim()
        self.b("check", ok=True)

    def test_a_hypothesis_the_claim_names_needs_a_test(self):
        self.judged(*self.ALL)
        self.edit("claim.md", "S1 passed.", "S1 passed, so H1 holds.")
        self.b("check", ok=True)
        self.edit("claim.md", "so H1 holds.", "so H2 holds.")
        self.fails("check", says="names H2, which has no test")

    def test_a_circle_in_the_ledger_is_named_and_does_not_hang(self):
        self.judged(*self.ALL)
        self.edit("evidence.json", '"E1": {', '"X1": {"expr": "X2 + 1"}, "X2": {"expr": "X1 + 1"}, "E1": {')
        self.fails("check", says="'computed_from' goes round in a circle: X1, X2")
        self.assertIn("circle", self.b("graph", ok=True).stdout)
        (self.dir / "evidence.json").write_text("{")
        self.b("graph", ok=True)

    def test_an_older_run_is_warned(self):
        self.judged("S1 tests H1")
        self.make_legacy()
        self.assertIn("warn  no hypothesis is linked to", self.b("check", ok=True).stdout)

    def test_mermaid_text_is_safe(self):
        nasty = 'say "no" [x] {y} | z\n%%{init: {}}%% `md` #quot; <b> end ]"'
        self.ready()
        self.hyp(nasty)
        self.link("S1", "tests", "H1")
        self.assertEqual(self.state["hypotheses"][0]["text"], " ".join(nasty.split()))
        lines = self.b("graph", "--mermaid", ok=True).stdout.splitlines()
        self.assertEqual(lines[0], "flowchart LR")
        shown = next(l for l in lines if "H1" in l)
        self.assertRegex(shown, r'^  n\d+\["[^"\[\]{}|<>`%&]*"\]$')
        self.assertIn("say #34;no#34; #91;x#93; #123;y#125; #124; z #37;#37;", shown)
        self.assertIn("#35;quot#59;", shown)
        self.fails("graph", "--mermaid", "--json", says="not allowed with")

    def test_ids_of_different_kinds_may_be_the_same_word(self):
        self.judged(*self.ALL)
        self.edit("evidence.json", '"E1": {', '"S1": {"const": 3}, "end": {"expr": "S1 + 1"}, "E1": {')
        self.set_state(lambda st: st["verdicts"]["S1"]["evidence"].append("end"))
        text = self.b("graph", "--mermaid", ok=True).stdout
        self.assertRegex(text, r'n\d+\[\("S1 3: 3"\)\]')
        self.assertRegex(text, r'n\d+\[\("end 4: S1 \+ 1"\)\]')


class Duplicates(Base):
    def setUp(self):
        super().setUp()
        self.b("init", "--lens", "none", ok=True)
        self.b("hypothesis", "add", "Learned gating lowers the rollout error on collisions by 10%", ok=True)

    def test_a_close_one_is_refused_until_a_reason_is_given(self):
        again = "The rollout error on collisions is lowered 10% by learned gating"
        r = self.fails("hypothesis", "add", again, says="close to")
        self.assertRegex(r.stderr, r"H1 \(\d+% alike\): Learned gating")
        self.fails("hypothesis", "add", again, "--keep-both", " ", says="close to")
        self.assertEqual(len(self.state["hypotheses"]), 1)
        self.b("hypothesis", "add", again, "--keep-both", "a second wording for the appendix", ok=True)
        new = self.state["hypotheses"][1]
        self.assertEqual((new["keep_both"], new["close_to"]), ("a second wording for the appendix", ["H1"]))
        self.assertIn("kept beside H1: a second wording", self.b("graph", ok=True).stdout)

    def test_one_that_only_looks_close_is_recorded_and_named(self):
        for text, says in (("Learned gating raises the rollout error on collisions by 10%", "opposite of H1"),
                           ("Learned gating lowers the rollout error on collisions by 20%", "differs in 10 % / 20 % from H1"),
                           ("Learned gating lowers the rollout error on free flight by 10%", "differs in collisions / free flight from H1")):
            self.assertIn(says, self.b("hypothesis", "add", text, ok=True).stdout)

    def test_the_nearest_one_is_shown_when_the_words_do_not_decide(self):
        r = self.b("hypothesis", "add", "A learned gate makes the error smaller when bodies collide", ok=True)
        self.assertIn("nearest: H1", r.stdout)
        self.assertNotIn("nearest", self.b("hypothesis", "add", "Zinc shortens the common cold", ok=True).stdout)

    def test_an_empty_hypothesis_is_refused(self):
        self.fails("hypothesis", "add", "  ", says="usage")
        self.fails("hypothesis", "add", says="usage")

    MODEL = """
import os
assert os.environ["HF_HUB_OFFLINE"] == "1"
class Vector(tuple):
    def astype(self, kind): return self
    def __matmul__(self, other): return float(sum(a * b for a, b in zip(self, other)))
class StaticModel:
    @classmethod
    def from_pretrained(cls, path):
        assert os.path.isdir(path)
        return cls()
    def encode(self, texts):
        return [Vector(("zinc" in t.lower(), "zinc" not in t.lower())) for t in texts]
"""

    def with_model(self, folder, *words):
        with mock.patch.dict(os.environ, {graph.MODEL_VAR: str(folder), "PYTHONPATH": str(self.dir / "lib")}):
            return self.b("hypothesis", "add", *words)

    def test_a_local_model_catches_a_rewording(self):
        (self.dir / "lib").mkdir()
        (self.dir / "lib" / "model2vec.py").write_text(self.MODEL)
        r = self.with_model(self.dir / "lib", "Gates that are trained cut mistakes when bodies hit each other")
        self.assertIn("H1 (100% alike)", r.stderr)
        r = self.with_model(self.dir / "lib", "Gates that are trained add mistakes and raise failures when bodies hit")
        self.assertEqual(r.returncode, 0, r.stderr)     # the guard against opposites holds here too
        self.assertIn("opposite of H1", r.stdout)
        self.assertEqual(self.with_model(self.dir / "lib", "Zinc shortens colds").returncode, 0)

    def test_a_model_that_cannot_be_used_is_said_and_never_fetched(self):
        (self.dir / "lib").mkdir()
        (self.dir / "lib" / "model2vec.py").write_text("raise SystemExit('the library was loaded')")
        r = self.with_model("someone/some-model", "Zinc shortens colds")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("it is not a folder", r.stderr)
        (self.dir / "lib" / "model2vec.py").write_text("raise ImportError('no numpy')")
        r = self.with_model(self.dir / "lib", "Rust programs start quickly")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("Comparing words only", r.stderr)


if __name__ == "__main__":
    unittest.main()
