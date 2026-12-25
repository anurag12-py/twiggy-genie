import unittest
from catalogue_grounding import resolve_dish,dish_problem,restaurant_problem,restaurant_request

class CatalogueTests(unittest.TestCase):
    def test_chicken_alias(self):
        self.assertEqual(resolve_dish("chicken biryani for two",["Hyderabadi Chicken Biryani","Mutton Biryani"]),"Hyderabadi Chicken Biryani")
    def test_not_mutton(self):
        self.assertIsNone(resolve_dish("chicken biryani for two",["Mutton Biryani"]))
        self.assertIn("not in",dish_problem("chicken biryani for two",["Mutton Biryani"]))
    def test_ambiguous_alias(self):
        names=["Hyderabadi Chicken Biryani","Lucknowi Chicken Biryani"]
        self.assertIsNone(resolve_dish("chicken biryani",names))
        self.assertIn("Several",dish_problem("chicken biryani",names))
        self.assertEqual(resolve_dish("Lucknowi Chicken Biryani",names),names[1])
    def test_plural(self):
        self.assertEqual(resolve_dish("order 10 paneer biryanis",["Paneer Biryani"]),"Paneer Biryani")
    def test_regular(self):
        self.assertEqual(resolve_dish("Masala Dosa please",["Masala Dosa"]),"Masala Dosa")
    def test_unknown_restaurant(self):
        text="order from Spice House 7, whatever they recommend"
        self.assertEqual(restaurant_request(text),"spice house 7")
        self.assertIn("not available",restaurant_problem(text,[{"name":"Spice House 8"}]))
    def test_known_restaurant_no_substitution(self):
        text="order from Urban Co 37"
        self.assertIn("Discover food",restaurant_problem(text,[{"name":"Urban Co 37"}]))
    def test_generic(self):
        self.assertIsNone(restaurant_request("order something spicy"))
        self.assertIsNone(restaurant_request("order from any restaurant"))

if __name__=="__main__": unittest.main()
