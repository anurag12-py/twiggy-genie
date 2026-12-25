"""Local deterministic unit tests; no API keys, database or payment required."""
import unittest
from conversation_intent import resolve, is_greeting, unresolved_reference, reset_state
from allergy_guard import check_allergies, parse_allergy_answer

P = {"diet":"veg", "allergens":["peanut"], "budget":500, "city":"Bengaluru"}

class IntentTests(unittest.TestCase):
    def test_greeting(self):
        self.assertTrue(is_greeting("Hello Genie!"))
        self.assertFalse(is_greeting("Hey, order food"))
    def test_stage_selection(self):
        self.assertEqual(resolve("the second one", {"stage":"food"}), "Choose dish 2")
        self.assertEqual(resolve("I'll go with the second one", {"stage":"restaurant"}), "Choose restaurant 2")
        self.assertEqual(resolve("first restaurant", {"stage":"selected"}), "Choose restaurant 1")
    def test_context_quantity(self):
        s = {"stage":"selected", "selected_dish":"Masala Dosa"}
        self.assertEqual(resolve("make it two", s), "make it 2 Masala Dosa")
        self.assertTrue(unresolved_reference("make it two", {}))
        self.assertEqual(resolve("under ₹250", s), "Masala Dosa under 250")
    def test_does_not_authorize(self):
        for t in ("yes", "confirm", "looks good", "pay now", "add it", "place order"):
            self.assertEqual(resolve(t, {"stage":"selected","selected_dish":"Dosa"}), t)
    def test_pending_keeps_raw(self):
        s = {"allergy_pending_text":"Suggest food","stage":"food"}
        self.assertEqual(resolve("the second one", s), "the second one")
    def test_sort(self):
        s = {"selected_dish":"Dosa","stage":"restaurant"}
        self.assertEqual(resolve("which is cheapest", s), "Cheapest")
        self.assertEqual(resolve("which arrives first", s), "Fastest")
    def test_reset_preserves(self):
        self.assertEqual(reset_state({"filters":{"exclude_allergens":["soy"]},"allergy_unknown":["sesame"],"food_options":[1]}),
                         {"filters":{"exclude_allergens":["soy"]},"allergy_unknown":["sesame"],"allergy_checked":False})

class AllergyTests(unittest.TestCase):
    def check(self, s, msg, parsed=None):
        return check_allergies(s, P, msg, parsed or {})
    def test_greeting_no_allergy_yet(self):
        self.assertEqual(self.check({}, "Hello"), (None,None))
    def test_first_search(self):
        s = {}
        prompt, resume = self.check(s,"Suggest vegetarian food under 300",{"diet":"veg","budget":300})
        self.assertTrue(prompt and not resume)
        self.assertFalse(s["allergy_checked"])
        self.assertEqual(self.check(s,"No known allergies"),(None,"Suggest vegetarian food under 300"))
        self.assertTrue(s["allergy_checked"])
        self.assertEqual(s["filters"]["exclude_allergens"],["peanut"])
    def test_revision_is_not_allergen(self):
        s = {}
        self.check(s,"Suggest food under 300",{"budget":300})
        prompt, resume = self.check(s,"Actually I want Masala Dosa",{"dish_name":"Masala Dosa"})
        self.assertTrue(prompt and not resume)
        self.assertNotIn("allergy_unknown",s)
        self.assertEqual(s["request_budget"],300)
        self.assertEqual(self.check(s,"dairy"),(None,"Actually I want Masala Dosa"))
        self.assertEqual(s["filters"]["exclude_allergens"],["dairy","peanut"])
    def test_empty_and_yes_are_not_confirmation(self):
        for answer in (" ", ",;,", "yes", "haan"):
            s = {}
            self.check(s,"Suggest food")
            prompt, resume = self.check(s, answer)
            self.assertTrue(prompt and not resume)
            self.assertFalse(s["allergy_checked"])
    def test_unknown_cannot_be_turned_off_by_cancel_or_reset(self):
        s = {}
        self.check(s,"Suggest food")
        self.check(s,"sesame")
        self.assertEqual(s["allergy_unknown"],["sesame"])
        self.check(s,"cancel")
        self.assertEqual(s["allergy_unknown"],["sesame"])
        s = reset_state(s)
        self.assertTrue(self.check(s,"Suggest food")[0])
        self.assertTrue(self.check(s,"No known allergies")[0])
        self.assertFalse(s["allergy_checked"])
        self.assertEqual(self.check(s,"Correction: dairy"),(None,"Suggest food"))
        self.assertNotIn("allergy_unknown",s)
        self.assertEqual(s["filters"]["exclude_allergens"],["dairy","peanut"])
    def test_mixed_explicit_unknown_is_stored(self):
        s = {}
        self.check(s,"Suggest food, I am allergic to sesame",{})
        self.assertIn("sesame",s["allergy_unknown"])
        self.assertFalse(s["allergy_checked"])
    def test_reconfirm_fresh_and_clear_old_options(self):
        s = {"allergy_checked":True,"filters":{"exclude_allergens":["soy"]},"restaurant_options":[1],"seen_foods":["old"]}
        self.check(s,"Suggest fresh food")
        self.assertFalse(s["allergy_checked"])
        self.assertNotIn("restaurant_options",s)
        self.assertNotIn("seen_foods",s)
        self.assertEqual(s["filters"]["exclude_allergens"],["peanut","soy"])
    def test_choice_pending_never_resumes_checkout(self):
        s = {}
        self.check(s,"Suggest food")
        self.assertTrue(self.check(s,"add to cart")[0])
        self.assertEqual(self.check(s,"none"),(None,"Suggest food"))
    def test_allergen_aliases(self):
        self.assertEqual(parse_allergy_answer("almonds and milk"),({"tree_nut","dairy"},[]))
        self.assertTrue(parse_allergy_answer(",,,")[1])

if __name__ == "__main__":
    unittest.main()
