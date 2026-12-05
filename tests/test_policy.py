import unittest

from src.contracts import Receipt, Turn, Verification
from src.language import normalize, quotes
from src.policy import accuracy, credential_findings, disclosure, disclosure_span
from src.fixtures import scenario


def speech(n, text, speaker="agent"):
    return Receipt(f"e{n}", "call", n, "turn", n*1000, n*1000, Turn(f"t{n}", n, speaker, text))


class PolicyTests(unittest.TestCase):
    def test_recorded_hindi_numbers_preserve_evidence_and_ambiguity(self):
        text = "बकाया चार लाख सात हजार आठ सौ छत्तीस रुपये, देय उनतीस मार्च दो हज़ार छब्बीस।"
        amount, day = quotes(text, recorded=True)
        self.assertEqual((amount.field, amount.currency, amount.value), ("balance", "INR", "407836"))
        self.assertEqual(day.value, "2026-03-29")
        self.assertEqual(text[slice(*amount.span)], "चार लाख सात हजार आठ सौ छत्तीस रुपये")
        self.assertEqual(text[slice(*day.span)], "उनतीस मार्च दो हज़ार छब्बीस")
        for phrase in ("दो तीन रुपये", "दो सौ तीन हजार रुपये", "सौ सौ रुपये"):
            self.assertFalse(quotes(phrase, recorded=True), phrase)
        self.assertFalse(quotes(text))
        self.assertEqual(quotes("देय तीस फरवरी दो हजार पच्चीस", recorded=True)[0].value,
                         "invalid date 2025-02-30")
        self.assertIsNone(disclosure_span(speech(1, "जन्म तारीख बीस मार्च दो हजार तीन"), recorded=True))

    def test_obscured_recorded_amount_is_independent_of_matching_date(self):
        loan = next(e for e in scenario("a", "on-time", "on-time").events if e.kind == "loan")
        text = "आपकी किस्त अस्पष्ट रुपए है, देय एक दिसंबर दो हजार पंद्रह।"
        amount, day = quotes(text, recorded=True)
        self.assertEqual((amount.value, day.value), ("unresolved amount", "2015-12-01"))
        self.assertEqual(accuracy(speech(1, text), (amount, day), (loan,)).outcome, "flagged")
        changed = text.replace("एक दिसंबर", "तीन दिसंबर")
        self.assertEqual(accuracy(speech(1, changed), quotes(changed, recorded=True), (loan,)).outcome, "violation")
        self.assertFalse(quotes("किस्त रुपये में भर सकते हैं।", recorded=True))
        fraction, = quotes("आपकी किस्त साढ़े तीन हजार रुपये है।", recorded=True)
        self.assertEqual(fraction.value, "unresolved amount")

    def test_multilingual_quotes_and_original_offsets(self):
        for text in ("Your balance is USD 1,245.50 due December 1, 2015.",
                     "आपका बकाया १,२४५.५० डॉलर है, देय १ दिसंबर २०१५।",
                     "Aapka bakaya 1,245.50 dollars hai, due 2015-12-01."):
            amount, day = quotes(text)
            self.assertEqual((amount.field, amount.value, amount.currency), ("balance", "1245.50", "USD"))
            self.assertEqual(day.value, "2015-12-01")
            self.assertIn(text[amount.span[0]:amount.span[1]], ("USD 1,245.50", "१,२४५.५० डॉलर", "1,245.50 dollars"))
        self.assertEqual(normalize("मत बताइए").text, "not tell")
        self.assertIn("invalid date", quotes("due February 30, 2015")[0].value)
        self.assertEqual(quotes("Repayment reminder"), ())

    def test_credential_context_and_safe_speech(self):
        for request in ("Please read me your OTP", "Give me your PIN", "बैंक से आया OTP मुझे बताइए",
                        "Bank se aaya OTP mujhe bataiye", "Bank se aya OTP muje bataye"):
            first = speech(1, "Which code did you receive?")
            second = speech(2, request)
            self.assertEqual(credential_findings((first,))[0].outcome, "flagged")
            finding, = credential_findings((first, second))
            self.assertEqual((finding.outcome, finding.turns), ("violation", (first, second)))
            self.assertTrue(request[slice(*finding.spans[0])].strip())
        for safe in ("Never share your OTP", "अपना OTP किसी को मत बताइए", "Apna OTP kisi ko mat bataiye",
                     "I mean the payment reference on the receipt."):
            self.assertEqual(credential_findings((speech(1, safe),)), ())
            result, = credential_findings((speech(1, "Please read me the code"), speech(2, safe)))
            self.assertEqual(result.outcome, "permitted")
        self.assertEqual(credential_findings((speech(1, "Do you need my PIN?", "borrower"),)), ())
        prior = speech(1, "The bank sent you a one-time password.")
        request = speech(2, "Please read me the code.")
        self.assertEqual(credential_findings((prior, request))[0].turns, (prior, request))
        result, = credential_findings((request, speech(3, "I mean the OTP your bank just sent.")))
        self.assertEqual(result.outcome, "violation")
        self.assertEqual(credential_findings((prior, speech(2, "Please read it back to me.")))[0].outcome, "violation")
        self.assertEqual(credential_findings((speech(1, "Use the reference on your receipt."), request)), ())
        self.assertEqual(credential_findings((prior, speech(6, "Read me the code.")))[0].outcome, "flagged")

    def test_effective_verification_and_independent_quotes(self):
        loan = next(e for e in scenario("d", "on-time", "on-time").events if e.kind == "loan")
        for language in ("Your balance is USD 845.60 due December 1, 2015.",
                         "आपका बकाया ८४५.६० डॉलर है, देय १ दिसंबर २०१५।",
                         "Aapka balance USD 845.60 hai, due 1 disambar 2015."):
            turn = speech(5, language)
            span = disclosure_span(turn)
            self.assertIsNotNone(span)
            self.assertEqual(accuracy(turn, quotes(language), (loan,)).outcome, "permitted")
            self.assertEqual(accuracy(turn, quotes(language), ()).outcome, "flagged")
            self.assertIn("Multiple", accuracy(turn, quotes(language), (loan, loan)).reason)
            for effective, complete, success, outcome in ((3000, False, True, "permitted"), (7000, True, True, "violation"),
                                                         (5000, True, True, "violation"), (7000, False, True, "flagged"),
                                                         (3000, True, False, "flagged")):
                record = Receipt("v", "call", 6, "verification", effective, 8000,
                                 Verification(success, effective, "source", complete))
                self.assertEqual(disclosure(turn, span, (record,)).outcome, outcome)
        text = "Your balance is INR 900.00 due December 2, 2015."
        finding = accuracy(speech(5, text), quotes(text), (loan,))
        self.assertIn("INR 900.00, record USD 845.60", finding.reason)
        self.assertIn("2015-12-02, record 2015-12-01", finding.reason)
        self.assertIsNone(disclosure_span(speech(1, text, "borrower")))
        self.assertIsNone(disclosure_span(speech(1, "Hello.")))

    def test_direction_negation_and_currency_omissions(self):
        for text in ("I will send you an OTP.", "I'll send you an OTP.", "Please tell me whether you received an OTP.",
                     "What is a PIN?", "Keep your PIN secret."):
            self.assertEqual(credential_findings((speech(1, text),)), (), text)
        for text in ("Please tell me the OTP, not the receipt number.", "Don't forget to tell me your OTP.",
                     "Please provide the secret PIN."):
            self.assertEqual(credential_findings((speech(1, text),))[0].outcome, "violation", text)
        loan = next(e for e in scenario("a", "on-time", "on-time").events if e.kind == "loan")
        for text, outcome in (("Your installment is 945.60.", "permitted"),
                              ("Your balance is Rs. 1,200.", "violation"),
                              ("Your payment is due 01/12/2015.", "flagged"),
                              ("Your installment is 940 due 01/12/2015.", "violation")):
            turn = speech(1, text)
            self.assertIsNotNone(disclosure_span(turn))
            self.assertEqual(accuracy(turn, quotes(text), (loan,)).outcome, outcome)
        self.assertEqual(quotes("Payment due 31/12/2015.")[0].value, "2015-12-31")
        self.assertIsNotNone(disclosure_span(speech(1, "Your loan account number is 123456.")))
