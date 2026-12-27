"""The graph of hypotheses, tests and evidence, and the check for a hypothesis that is already recorded."""
import hashlib
import unittest

import helpers  # noqa: F401  (puts src/ on the path)
from burhan import graph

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


if __name__ == "__main__":
    unittest.main()
