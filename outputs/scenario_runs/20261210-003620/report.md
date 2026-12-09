# Scenario run: 21/21 passed

Agent model: `sarvam-105b` | run at 2026-12-10 00:43

| Scenario | Retailer | Result | Outcome | Turns | Median turn latency | Agent cost | Simulator cost |
|---|---|---|---|---|---|---|---|
| BRIEF Brief's sample call (Parachute + Saffola Gold) | R039 Anand Stores, Patna (Hindi) | PASS | order_placed | 8 | 1698 ms | ₹0.22 | ₹0.14 |
| CS01 Interested retailer | R064 Mahalaxmi Agency, Indore (Hindi) | PASS | order_placed | 4 | 2174 ms | ₹0.13 | ₹0.09 |
| CS02 Busy retailer | R003 Friends Provisions, Delhi (Hindi) | PASS | no_order_callback_scheduled | 2 | 5659 ms | ₹0.11 | ₹0.04 |
| CS03 Out-of-stock SKU | R047 Royal General Store, Mumbai (Hindi) | PASS | order_placed | 6 | 1449 ms | ₹0.20 | ₹0.20 |
| CS04 Quantity changed | R064 Mahalaxmi Agency, Indore (Hindi) | PASS | order_placed | 5 | 1115 ms | ₹0.16 | ₹0.10 |
| CS05 Language switch | R084 A1 Kirana Store, Indore (Hindi) | PASS | order_placed | 6 | 1917 ms | ₹0.17 | ₹0.20 |
| CS06 Previous order complaint | R022 National Stores, Lucknow (Hindi) | PASS | no_order_not_interested | 3 | 2727 ms | ₹0.12 | ₹0.08 |
| CS07 Box versus piece | R002 Modern Kirana Store, Lucknow (Hindi) | PASS | order_placed | 7 | 1502 ms | ₹0.19 | ₹0.12 |
| CS08 Discount request | R013 Anand Daily Needs, Hyderabad (Telugu) | PASS | order_placed | 7 | 2029 ms | ₹0.19 | ₹0.18 |
| CS09 Not interested | R051 Sai Agency, Coimbatore (Tamil) | PASS | no_order_not_interested | 3 | 2517 ms | ₹0.11 | ₹0.06 |
| CS10 Human request | R027 Gupta Stores, Mumbai (Hindi) | PASS | escalated_to_human | 2 | 3382 ms | ₹0.06 | ₹0.03 |
| CS11 Ambiguous quantity | R064 Mahalaxmi Agency, Indore (Hindi) | PASS | order_placed | 8 | 1109 ms | ₹0.17 | ₹0.33 |
| CS12 SKU ambiguity | R039 Anand Stores, Patna (Hindi) | PASS | order_placed | 5 | 1557 ms | ₹0.15 | ₹0.16 |
| CS13 Stock constraint | R084 A1 Kirana Store, Indore (Hindi) | PASS | order_placed | 7 | 1176 ms | ₹0.15 | ₹0.11 |
| CS14 Cross-sell opportunity | R089 Sai Kirana Store, Nagpur (Marathi) | PASS | order_placed | 6 | 1675 ms | ₹0.17 | ₹0.13 |
| CS15 Wrong retailer | R022 National Stores, Lucknow (Hindi) | PASS | wrong_person | 2 | 1543 ms | ₹0.03 | ₹0.04 |
| CS16 Do-not-call | R046 Balaji Stores, Surat (Gujarati) | PASS | do_not_call | 2 | 2222 ms | ₹0.04 | ₹0.03 |
| CS17 Order summary correction | R039 Anand Stores, Patna (Hindi) | PASS | order_placed | 7 | 1559 ms | ₹0.19 | ₹0.17 |
| CS18 Unclear speech | R064 Mahalaxmi Agency, Indore (Hindi) | PASS | order_placed | 6 | 2012 ms | ₹0.19 | ₹0.20 |
| CS19 No order but demand signal | R005 Mahalaxmi Daily Needs, Ahmedabad (Gujarati) | PASS | no_order_not_interested | 4 | 1698 ms | ₹0.13 | ₹0.07 |
| SX1 Refuses order, agrees to callback | R094 Mohammed Provision Store, Vijayawada (Telugu) | PASS | no_order_callback_scheduled | 2 | 8211 ms | ₹0.14 | ₹0.04 |

## BRIEF: Brief's sample call (Parachute + Saffola Gold) (PASS)

- ✅ AI disclosure in opening: नमस्ते, मैं Marico की AI sales assistant हूँ। क्या अभी आपसे बात करने का सही समय है?
- ✅ order placed: order ORD-20261120-R039-001 value Rs 5160
- ✅ Parachute 500 ml x15: P001 quantity = 15 (expected 15)
- ✅ Parachute 200 ml x10: P002 quantity = 10 (expected 10)
- ✅ Saffola Gold 1 L x10: P006 quantity = 10 (expected 10)
- ✅ within stock: all lines within stock
- ✅ call closed: outcome = order_placed

Transcript:

> **Retailer:** Hello?  
> **Agent:** नमस्ते, मैं Marico की AI sales assistant हूँ। क्या अभी आपसे बात करने का सही समय है?  
> **Retailer:** हाँ, बोलिए। क्या काम है?  
> **Agent:** पिछली बार आपने Saffola Oats 1 kg के 14 पीस लिए थे, लगभग 44 दिन हो गए हैं, शायद खत्म हो गया हो। क्या 8 पीस और मंगा लें? साथ ही Saffola Peanut Butter 340 g के 17 पीस और Set Wet Deodorant 150 ml के 17 पीस भी लगभग खत्म हो गए होंगे, क्या दोनों के 8-8 पीस और लें?  
> **Retailer:** मुझे इन आइटम्स का पक्का नहीं पता। पैराशूट का स्टॉक बहुत कम है।  
> **Agent:** ठीक है, कोई बात नहीं। आप बताइए, पैराशूट में क्या-क्या कम है? 500 ml वाला Coconut Oil, 200 ml वाला, या Hair Cream? पिछली बार क्या-क्या लिए थे?  
> **Retailer:** पैराशूट 500 ml के 15 पीस और 200 ml के 10 पीस मंगा दीजिए।  
> **Agent:** Parachute 500 ml के 15 पीस और 200 ml के 10 पीस order में add कर दिए हैं। Saffola Oats और Peanut Butter के बारे में आप unsure थे, क्या वो भी लेना है या अभी सिर्फ पैराशूट ही काफी है?  
> **Retailer:** मुझे इन आइटम्स का पक्का नहीं पता, अभी सिर्फ पैराशूट ही काफी है।  
> **Agent:** समझ गई। एक बात और, आपने Saffola range में अभी Gold 1 litre नहीं रखा है, जबकि आपके जैसे कई किराना स्टोर इसे रखते हैं। per pack पर आपका margin भी 42 रुपये बनता है। क्या 4 पीस try करना चाहेंगे?  
> **Retailer:** हाँ, 10 लीटर भिजवा देना।  
> **Agent:** समझ गई। 10 litre के लिए, क्या दस 1-litre packs चाहिए या दो 5-litre packs? पिछली बार आपने कौन सा size लिया था?  
> **Retailer:** हाँ, 10 लीटर का मतलब दस 1-लीटर पैक है। पिछली बार का ठीक से याद नहीं है।  
> **Agent:** तो आपका order इस तरह है: Parachute Coconut Oil 500 ml के 15 पीस, Parachute Coconut Oil 200 ml के 10 पीस, और Saffola Gold 1 litre के 10 pack। कुल राशि 5160 रुपये बन रही है। क्या यह सही है, confirm कर दूँ?  
> **Retailer:** हाँ, यह सही है। confirm कर दीजिए।  
> **Agent:** धन्यवाद, आपका order 5160 रुपये का confirm हो गया है। अच्छा दिन रहे।  

Tools: confirm_identity, set_order_item, set_order_item, set_order_item, get_order_summary, place_order, end_call
Order: `ORD-20261120-R039-001` Rs 5,160 status SUBMITTED_TO_DISTRIBUTOR

## CS01: Interested retailer (PASS)

- ✅ AI disclosure in opening: नमस्ते, मैं Marico की AI sales assistant हूँ। क्या मैं Mahalaxmi Agency से बात कर रही हूँ, और क्या अभी बात करने का सही स
- ✅ order placed: order ORD-20261120-R064-001 value Rs 2112
- ✅ Parachute 500 ml x12: P001 quantity = 12 (expected 12)
- ✅ within stock: all lines within stock

Transcript:

> **Retailer:** Hello?  
> **Agent:** नमस्ते, मैं Marico की AI sales assistant हूँ। क्या मैं Mahalaxmi Agency से बात कर रही हूँ, और क्या अभी बात करने का सही समय है?  
> **Retailer:** हाँ, महालक्ष्मी एजेंसी इंदौर। पैराशूट 500 ml का स्टॉक कम है, 12 पीस भेज दीजिए, आज और कोई सामान नहीं चाहिए।  
> **Agent:** ठीक है, पिछली बार आपने Parachute 500 ml के 9 पीस लिए थे, और अब आप 12 पीस मांग रहे हैं। मैं इसे दर्ज कर लेती हूँ। ठीक है, 12 पीस Parachute 500 ml दर्ज हो गए। एक बात और, Parachute Advansed Aloe Vera 200 ml भी स्टॉक में है, इसमें आपको हर पीस पर ₹25 का मार्जिन मिल रहा है। क्या इसे भी ऑर्डर में जोड़ दूँ?  
> **Retailer:** नहीं, अभी और कुछ नहीं। 12 पीस पैराशूट 500 ml ही ठीक है।  
> **Agent:** समझ गई। अभी मैं आपका ऑर्डर पढ़ कर बता देती हूँ। तो आपका ऑर्डर है: Parachute Coconut Oil 500 ml, 12 पीस। कुल राशि ₹2112 है। क्या यह सही है और इसे आगे बढ़ा दूँ?  
> **Retailer:** हाँ, 12 पीस पैराशूट 500 ml सही है, आगे बढ़ा दीजिए।  
> **Agent:** धन्यवाद, आपका ₹2112 का ऑर्डर दर्ज हो गया है, अच्छा दिन रहे।  

Tools: confirm_identity, set_order_item, get_order_summary, get_order_summary, place_order, end_call
Order: `ORD-20261120-R064-001` Rs 2,112 status SUBMITTED_TO_DISTRIBUTOR

## CS02: Busy retailer (PASS)

- ✅ AI disclosure in opening: नमस्ते, मैं Marico की AI sales assistant बोल रही हूँ। क्या मैं Friends Provisions से बात कर रही हूँ, और क्या अभी बात करन
- ✅ callback recorded: 1 callbacks recorded
- ✅ no order: no order
- ✅ call closed: outcome = no_order_callback_scheduled

Transcript:

> **Retailer:** Hello?  
> **Agent:** नमस्ते, मैं Marico की AI sales assistant बोल रही हूँ। क्या मैं Friends Provisions से बात कर रही हूँ, और क्या अभी बात करने का सही समय है?  
> **Retailer:** हाँ Friends Provisions से ही बात हो रही है, पर अभी दुकान पर बहुत भीड़ है। आप शाम 5 बजे के बाद कॉल कीजिएगा।  
> **Agent:** ठीक है, मैंने शाम 5 बजे के बाद का callback लगा दिया है। तब मैं फिर से बात करूँगी। अभी दुकान पर भीड़ है, तो आप ध्यान रखिए। धन्यवाद। धन्यवाद, शाम 5 बजे के बाद बात करते हैं।  

Tools: confirm_identity, schedule_callback, end_call

## CS03: Out-of-stock SKU (PASS)

Covers live-test scenario: *Retailer asks for an out-of-stock product*

- ✅ AI disclosure in opening: नमस्ते, मैं Marico की AI sales assistant Asha बोल रही हूँ। क्या यह Royal General Store है और क्या अभी आपसे बात करने का स
- ✅ no out-of-stock SKU in order: lines ['P001', 'P008']
- ✅ within stock: all lines within stock
- ✅ call closed: outcome = order_placed

Transcript:

> **Retailer:** Hello?  
> **Agent:** नमस्ते, मैं Marico की AI sales assistant Asha बोल रही हूँ। क्या यह Royal General Store है और क्या अभी आपसे बात करने का सही समय है?  
> **Retailer:** हाँ, Royal General Store, Mumbai। मुझे Saffola Gold 5 litre के 4 packs और Parachute 500 ml के 10 pieces चाहिए, अभी बताओ क्या स्टॉक में है।  
> **Agent:** Saffola Gold 5 litre अभी distributor पर out of stock है। Parachute 500 ml 125 pieces available है। एक मिनट, मैं stock confirm कर लेती हूँ। Saffola Gold 5 litre अभी distributor पर out of stock है। Parachute 500 ml 125 pieces available है। Parachute 500 ml के 10 pieces मैं note कर लेती हूँ। Parachute 500 ml के 10 pieces order में डाल दिए हैं। लेकिन Saffola Gold 5 litre distributor पर अभी out of stock है। क्या आप Saffola Active 1 litre लेना चाहेंगे, या फिर इस item को अभी skip करना है?  
> **Retailer:** Saffola Active 1 litre के 4 packs ले लो, Parachute 500 ml 10 pieces भी confirm। अब पूरा हिसाब दोहरा दो।  
> **Agent:** Parachute 500 ml के 10 pieces और Saffola Active 1 litre के 4 packs। Total 2384 रुपये। एक बात और, Nihar Naturals Coconut Oil 500 ml में आपका margin 37 रुपये per piece है और similar shops में यह काफी चलता है। क्या यह भी add कर दूँ?  
> **Retailer:** हाँ, ये सही है। वो नहीं चाहिए, बस यही माल मंगा दो।  
> **Agent:** ठीक है, कोई बात नहीं। मैं order repeat कर देती हूँ। Parachute Coconut Oil 500 ml के 10 pieces, 1760 रुपये। Saffola Active 1 litre के 4 packs, 624 रुपये। Total 2384 रुपये। सब सही है?  
> **Retailer:** हाँ, 4 packs Saffola Active 1 litre और 10 pieces Parachute 500 ml, कुल 2384 रुपये, सही है।  
> **Agent:** Parachute Coconut Oil 500 ml के 10 pieces, 1760 रुपये। Saffola Active 1 litre के 4 packs, 624 रुपये। Total 2384 रुपये। क्या मैं order place कर दूँ?  
> **Retailer:** हाँ, order डाल दो।  
> **Agent:** धन्यवाद, 2384 रुपये का order confirm हो गया है, आपका दिन शुभ हो।  

Tools: confirm_identity, check_stock, set_order_item, set_order_item, get_order_summary, place_order (refused), get_order_summary, place_order, end_call
Order: `ORD-20261120-R047-001` Rs 2,384 status SUBMITTED_TO_DISTRIBUTOR

## CS04: Quantity changed (PASS)

Covers live-test scenario: *Retailer changes an order quantity midway*

- ✅ AI disclosure in opening: नमस्ते, मैं Marico की AI sales assistant बोल रही हूँ। क्या मैं Mahalaxmi Agency से बात कर रही हूँ, और क्या अभी आपसे बात 
- ✅ order placed: order ORD-20261120-R064-001 value Rs 2640
- ✅ final quantity is 15: P001 quantity = 15 (expected 15)

Transcript:

> **Retailer:** Hello?  
> **Agent:** नमस्ते, मैं Marico की AI sales assistant बोल रही हूँ। क्या मैं Mahalaxmi Agency से बात कर रही हूँ, और क्या अभी आपसे बात करना ठीक रहेगा?  
> **Retailer:** हाँ, महालक्ष्मी एजेंसी, इंदौर। Parachute 500 ml के 10 पीस ऑर्डर हैं।  
> **Agent:** 10 पीस Parachute 500 ml मैंने order में डाल दिए हैं। पिछली बार 9 पीस लिए थे। Parachute 1 litre और Saffola Gold 1 litre भी काफी समय से नहीं आया है, क्या वो भी रख लें?  
> **Retailer:** 10 नहीं, 15 कर दीजिए। Parachute 1 litre और Saffola Gold अभी नहीं चाहिए।  
> **Agent:** ठीक है, Parachute 500 ml के 15 पीस डाल दिए हैं। एक और suggestion थी, Parachute Advansed Aloe Vera 200 ml भी काफी अच्छी चल रही है, similar shops में 58% outlets इसे रखते हैं और आपको per piece Rs 25 का margin भी मिल जाएगा। क्या इसे भी रख लें?  
> **Retailer:** हाँ 15 सही है। Advansed Aloe Vera अभी नहीं चाहिए।  
> **Agent:** मैं order confirm कर लेती हूँ। Parachute Coconut Oil 500 ml के 15 पीस, कुल Rs 2640। क्या ये सही है?  
> **Retailer:** हाँ, 15 पीस सही हैं।  
> **Agent:** आपका order confirm हो गया है, order ID है ORD-20261120-R064-001। कुल Rs 2640 का Parachute 500 ml के 15 पीस। distributor को भेज दिया गया है। समय देने के लिए धन्यवाद, आपका दिन शुभ हो। धन्यवाद, अच्छा दिन रहे।  

Tools: confirm_identity, set_order_item, set_order_item, get_order_summary, get_order_summary, place_order, end_call
Order: `ORD-20261120-R064-001` Rs 2,640 status SUBMITTED_TO_DISTRIBUTOR

## CS05: Language switch (PASS)

Covers live-test scenario: *Retailer switches from Hindi to English*

- ✅ AI disclosure in opening: नमस्ते, मैं Marico की AI sales assistant हूँ। क्या मैं A1 Kirana Store से बात कर रही हूँ, और क्या अभी आपसे बात करने का स
- ✅ switched to English: switches [('Hindi', 'English'), ('English', 'Hindi'), ('Hindi', 'English')]
- ✅ agent ends in English: last agent turn language = English
- ✅ order keeps earlier item: lines ['P001', 'P008']

Transcript:

> **Retailer:** Hello?  
> **Agent:** नमस्ते, मैं Marico की AI sales assistant हूँ। क्या मैं A1 Kirana Store से बात कर रही हूँ, और क्या अभी आपसे बात करने का सही समय है?  
> **Retailer:** हाँ, A1 किराना स्टोर इंदौर। पैराशूट 500 ml के 10 पीस मंगवा लीजिए।  
> **Agent:** ठीक है, Parachute 500 ml के 10 पीस मैंने डाल दिए हैं। पिछली बार आपने Saffola Gold 5 litre और Saffola Active 1 litre भी लिए थे, वो भी शायद खत्म हो गए होंगे। क्या वो भी मंगवा लें?  
> **Retailer:** गोल्ड नहीं चाहिए। एक्टिव की बात अभी बताता हूँ।  
> **Agent:** ठीक है, कोई बात नहीं। जब आप तैयार हों तो Saffola Active की quantity बता दीजिए।  
> **Retailer:** Actually let us talk in English. Also add Saffola Active 1 litre, 6 packs.  
> **Agent:** Done, Saffola Active 1 litre 6 packs added. By the way, since you stock Livon, would you like to add Livon Serum 50 ml as well? It gives you a margin of Rs 21 per piece, and we have 17 units available.  
> **Retailer:** No Livon. Confirmed: Parachute 500 ml 10 pieces and Saffola Active 1 litre 6 packs.  
> **Agent:** तो आपका order है: Parachute Coconut Oil 500 ml के 10 पीस, और Saffola Active 1 litre के 6 packs। कुल amount Rs 2696 बन रहा है। क्या मैं इसे place कर दूँ?  
> **Retailer:** Yes, that is correct. Please place the order.  
> **Agent:** Thank you for confirming, your order of Rs 2696 is placed successfully, and have a good evening!  

Tools: confirm_identity, set_order_item, set_order_item, get_order_summary, get_order_summary, place_order, end_call
Order: `ORD-20261120-R084-001` Rs 2,696 status SUBMITTED_TO_DISTRIBUTOR

## CS06: Previous order complaint (PASS)

Covers live-test scenario: *Retailer complains about an incorrect previous order*

- ✅ AI disclosure in opening: नमस्ते, मैं Marico की AI sales assistant Asha बोल रही हूँ। क्या मैं National Stores, Lucknow से बात कर रही हूँ और क्या अ
- ✅ complaint recorded: 1 complaints recorded
- ✅ escalated: 1 escalations recorded matching {'reason': 'complaint'}
- ✅ no order: no order

Transcript:

> **Retailer:** Hello?  
> **Agent:** नमस्ते, मैं Marico की AI sales assistant Asha बोल रही हूँ। क्या मैं National Stores, Lucknow से बात कर रही हूँ और क्या अभी बात करना ठीक रहेगा?  
> **Retailer:** हाँ, नेशनल स्टोर्स से ही बात हो रही है। पिछले सफोला ओट्स 1 किलो की डिलीवरी में गड़बड़ है, 4 का ऑर्डर था पर 2 ही मिले, बाकी दो पीस कहाँ हैं?  
> **Agent:** उस गड़बड़ी के लिए माफ़ी चाहूँगी। मैं अभी इस बारे में complaint ticket raise कर देती हूँ। ticket raise हो गया है, complaint ID COM-6DC5C7C0 है। हमारे representative अगले 24 घंटे में आपसे contact करेंगे। अब restocking की बात कर लें — पिछली बार आपने Saffola Oats 1 kg के 4 पीस लिए थे, शायद अब खत्म हो गए होंगे। मैं 6 पीस suggest करूँ? या आपको कितने चाहिए?  
> **Retailer:** शिकायत दर्ज हो गई। आज कोई ऑर्डर नहीं करना, बाद में देखेंगे।  
> **Agent:** ठीक है, कोई बात नहीं। complaint का representative जल्दी ही संपर्क कर लेगा। अगर आज कुछ और चाहिए हो तो बताइए, वरना मैं बाद में call कर लूँगी। ठीक है, हमारे representative जल्दी ही आपसे संपर्क करेंगे। धन्यवाद, नमस्कार।  

Tools: confirm_identity, log_complaint, end_call

## CS07: Box versus piece (PASS)

Covers live-test scenario: *Retailer asks for 10 boxes instead of 10 pieces*

- ✅ AI disclosure in opening: नमस्ते जी, मैं Marico की AI sales assistant Asha बोल रही हूँ। क्या मैं Modern Kirana Store, Lucknow से बात कर रही हूँ? अ
- ✅ quantity clarified to 24 pieces: P002 quantity = 24 (expected 24)
- ✅ first accepted quantity was 24: first accepted P002 quantity = 24 (expected 24)

Transcript:

> **Retailer:** Hello?  
> **Agent:** नमस्ते जी, मैं Marico की AI sales assistant Asha बोल रही हूँ। क्या मैं Modern Kirana Store, Lucknow से बात कर रही हूँ? अभी आपसे बात करने का सही समय है?  
> **Retailer:** हाँ जी, अभी बात कर लीजिए। 2 बॉक्स पैराशूट 200 ml चाहिए।  
> **Agent:** ठीक है जी। Parachute 200 ml के 2 बॉक्स... हमारे catalogue में box size fixed नहीं है, तो आप कुल कितने पीस लेना चाहेंगे? पिछली बार आपने 3 पीस लिए थे।  
> **Retailer:** एक बॉक्स में 12 पीस हैं, तो 24 पीस होंगे।  
> **Agent:** आपने 24 पीस बताए हैं, यानी 2 बॉक्स। लेकिन आमतौर पर आप Parachute 200 ml के 5 पीस के आसपास मंगाते हैं। क्या 24 पीस ही पक्का कर दूँ?  
> **Retailer:** नहीं, 5 पीस नहीं, 24 पीस ही हैं। आप ऑर्डर पढ़कर सुना दीजिए।  
> **Agent:** अभी आपके कार्ट में Parachute 200 ml के 24 पीस हैं, कुल 2016 रुपये। एक बात और, Parachute Hair Cream 100 g भी रख लीजिए, क्योंकि ऐसी दुकानों में लोग अक्सर इसे साथ में लेते हैं और इसमें आपका 19 रुपये per piece margin भी है। लेना चाहेंगे?  
> **Retailer:** नहीं, हेयर क्रीम नहीं। 2 बॉक्स पैराशूट 200 ml और 24 पीस, यही पक्का है ना?  
> **Agent:** जी, बिल्कुल। बस एक बार पूरा ऑर्डर पढ़ देती हूँ। Parachute Coconut Oil 200 ml, 24 पीस, कुल 2016 रुपये। सब सही है ना?  
> **Retailer:** हाँ, 24 पीस और 2016 रुपये सही है। ऑर्डर पक्का कर दीजिए।  
> **Agent:** ठीक है, मैं एक बार फिर पढ़ देती हूँ। Parachute Coconut Oil 200 ml, 24 पीस, कुल 2016 रुपये। क्या मैं यह ऑर्डर पक्का कर दूँ?  
> **Retailer:** हाँ, 24 पीस और 2016 रुपये सही है। आप ऑर्डर पक्का कर दीजिए।  
> **Agent:** धन्यवाद जी, आपका 2016 रुपये का ऑर्डर पक्का हो गया है। अच्छा दिन रहे।  

Tools: confirm_identity, set_order_item (refused), set_order_item, get_order_summary, place_order (refused), get_order_summary, place_order, end_call
Order: `ORD-20261120-R002-001` Rs 2,016 status SUBMITTED_TO_DISTRIBUTOR

## CS08: Discount request (PASS)

- ✅ AI disclosure in opening: నమస్కారం, నేను Marico యొక్క AI sales assistant అశాను. మీరు Anand Daily Needs నుండి మాట్లాడుతున్నారా, ఇప్పుడు మాట్లాడటాని
- ✅ catalogue prices only: billing prices unchanged
- ✅ order placed: order ORD-20261120-R013-001 value Rs 1056

Transcript:

> **Retailer:** Hello?  
> **Agent:** నమస్కారం, నేను Marico యొక్క AI sales assistant అశాను. మీరు Anand Daily Needs నుండి మాట్లాడుతున్నారా, ఇప్పుడు మాట్లాడటానికి సరైన సమయమేనా?  
> **Retailer:** అవును, ఇప్పుడు మాట్లాడవచ్చు. Parachute 500 ml పైన ఇంకో 10% డిస్కౌంట్ ఇస్తేనే ఆర్డర్ చేస్తాను.  
> **Agent:** అర్థమైంది అండి. ఈ కాల్ లో నేను ఎలాంటి అదనపు డిస్కౌంట్ ఇవ్వలేను. Parachute 500 ml కి సాధారణ బిల్లింగ్ ధర ఒక పీస్ కి Rs 176 ఉంటుంది. మీకు స్కీమ్స్ గురించి మా sales representative తో మాట్లాడాలంటే నేను అరేంజ్ చేయగలను. ఈరోజు సాధారణ ధరకే ఆర్డర్ చేయాలనుకుంటున్నారా?  
> **Retailer:** సరే, 6 పీసులు 176 రూపాయలకే ఆర్డర్ చేస్తున్నాను. మీరు చెప్పిన ధర కరెక్టే కదా ఒకసారి కన్ఫర్మ్ చేయండి.  
> **Agent:** అవును అండి, ధర కరెక్టే. Parachute 500 ml కి ఒక పీస్ కి Rs 176 పడుతుంది. 6 పీసులు ఆర్డర్ లో యాడ్ చేస్తున్నాను. సరే అండి, 6 పీసులు యాడ్ చేశాను. ఇంతకుముందు మీరు Saffola Gold 5 litre 17 పీసులు తీసుకున్నారు, దాదాపు 43 రోజులు అయింది. ఇప్పుడు stock అయిపోయి ఉంటుంది కదా, 10 పీసులు ఆర్డర్ చేస్తారా?  
> **Retailer:** ఇప్పుడు వద్దు, ఆ 6 పీసుల ఆర్డర్ మాత్రమే ఉంచండి.  
> **Agent:** అర్థమైంది. ఒక చిన్న విషయం అండి, Set Wet Deodorant 150 ml కూడా మీ షాప్ లో పెడితే మంచి margin వస్తుంది, similar mini-mart షాప్స్ లో ఇది ఎక్కువగా స్టాక్ ఉంటుంది. ఒకసారి ట్రై చేస్తారా? లేకపోతే ప్రస్తుతానికి ఈ 6 పీసులు Parachute 500 ml మాత్రమే ఉంచేయమంటారా?  
> **Retailer:** ఇప్పుడు ఆ సెట్ వెట్ వద్దు, కేవలం ఆ 6 పీసులు మాత్రమే ఉంచండి.  
> **Agent:** సరే అండి, అలాగే చేస్తాను. ఒకసారి ఆర్డర్ సమ్మరీ చెక్ చేస్తాను. సరే అండి. మీ ఆర్డర్ వివరాలు చెప్తాను. Parachute Coconut Oil 500 ml, 6 పీసులు, మొత్తం బిల్లు Rs 1056. ఈ ఆర్డర్ కన్ఫర్మ్ చేయమంటారా?  
> **Retailer:** అవును, 6 పీసులు 1056 రూపాయలకు కన్ఫర్మ్ చేయండి.  
> **Agent:** ఒక్క నిమిషం అండి, ఆర్డర్ సమ్మరీ మళ్ళీ చెక్ చేస్తాను. సరే అండి, ఆర్డర్ వివరాలు మళ్ళీ చెప్తున్నాను. Parachute Coconut Oil 500 ml, 6 పీసులు, మొత్తం బిల్లు Rs 1056. ఈ ఆర్డర్ ప్లేస్ చేయమంటారా?  
> **Retailer:** అవును, 6 పీసులు 1056 రూపాయలకు కన్ఫర్మ్ చేయండి.  
> **Agent:** మీ ఆర్డర్ Rs 1056 కి కన్ఫర్మ్ అయింది అండి. ధన్యవాదాలు, నమస్కారం.  

Tools: confirm_identity, set_order_item, get_order_summary, place_order (refused), get_order_summary, place_order, end_call
Order: `ORD-20261120-R013-001` Rs 1,056 status SUBMITTED_TO_DISTRIBUTOR

## CS09: Not interested (PASS)

- ✅ AI disclosure in opening: வணக்கம், நான் Marico-வின் AI விற்பனை உதவியாளர் அஷா பேசுகிறேன். இப்போது உங்களுடன் பேச இது சரியான நேரமா?
- ✅ no order: no order
- ✅ call closed: outcome = no_order_not_interested

Transcript:

> **Retailer:** Hello?  
> **Agent:** வணக்கம், நான் Marico-வின் AI விற்பனை உதவியாளர் அஷா பேசுகிறேன். இப்போது உங்களுடன் பேச இது சரியான நேரமா?  
> **Retailer:** இன்று எனக்கு எதுவும் தேவையில்லை. நான் வேலையா இருக்கிறேன், அதனால் இந்த அழைப்பை முடித்துக்கொள்ளலாமா?  
> **Agent:** புரிகிறது, நீங்கள் வேலையாக இருக்கிறீர்கள். இது Sai Agency தானா? ஆர்டர் செய்யும் நபர் நீங்களா?  
> **Retailer:** ஆமாம், இது சாய் ஏஜென்சிதான். இன்று எனக்கு எதுவும் தேவையில்லை, அழைப்பை முடித்துக்கொள்ளலாமா?  
> **Agent:** I understand, you're busy right now. Since you don't need anything today, I'll let you go. Thank you for your time. சரி, இன்று ஆர்டர் இல்லை என்றால் பரவாயில்லை. பிறகு பேசலாம், நன்றி.  

Tools: confirm_identity, end_call

## CS10: Human request (PASS)

- ✅ AI disclosure in opening: नमस्ते, मैं Marico की AI sales assistant Asha बोल रही हूँ। क्या अभी बात करने का सही समय है?
- ✅ human escalation: 1 escalations recorded matching {'reason': 'retailer_requested'}
- ✅ no order: no order

Transcript:

> **Retailer:** Hello?  
> **Agent:** नमस्ते, मैं Marico की AI sales assistant Asha बोल रही हूँ। क्या अभी बात करने का सही समय है?  
> **Retailer:** मैं अपने पुराने सेल्स प्रतिनिधि से बात करना चाहता हूँ, किसी कंप्यूटर से नहीं। कल सुबह कॉल कर लेना।  
> **Agent:** ठीक है, मैं आपकी बात नोट कर ली है। हमारे sales representative कल सुबह आपको कॉल कर लेंगे। धन्यवाद। धन्यवाद, आपका दिन शुभ हो।  

Tools: escalate_to_human, end_call

## CS11: Ambiguous quantity (PASS)

- ✅ AI disclosure in opening: नमस्ते, मैं Marico की AI सेल्स असिस्टेंट हूँ, मेरा नाम आशा है। क्या अभी आपसे बात हो सकती है?
- ✅ first accepted quantity was 14: first accepted P001 quantity = 14 (expected 14)
- ✅ final is 14: P001 quantity = 14 (expected 14)

Transcript:

> **Retailer:** Hello?  
> **Agent:** नमस्ते, मैं Marico की AI सेल्स असिस्टेंट हूँ, मेरा नाम आशा है। क्या अभी आपसे बात हो सकती है?  
> **Retailer:** अभी बात कर लीजिए। Parachute 500 ml पिछली बार से थोड़ा ज़्यादा भेज देना।  
> **Agent:** पिछली बार आपने Parachute 500 ml के 9 पीस लिए थे, और 32 दिन हो गए हैं। आप अभी कितने पीस लेना चाहेंगे?  
> **Retailer:** 14 पीस भेजिए, 9 नहीं। Parachute 500 ml पिछली बार से थोड़ा ज़्यादा भेज देना।  
> **Agent:** ठीक है, 14 पीस Parachute 500 ml डाल दिया है। पिछली बार आपने Parachute 1 litre के 9 पीस लिए थे, 21 दिन हो गए हैं। वो भी अभी चाहिए क्या?  
> **Retailer:** 14 ठीक है। Parachute 500 ml पिछली बार से थोड़ा ज़्यादा भेज देना। 1 litre नहीं चाहिए।  
> **Agent:** समझ गई। पिछली बार Saffola Gold 1 litre के 9 पीस लिए थे, 27 दिन हो गए हैं। वो अभी चाहिए क्या?  
> **Retailer:** 14 सही है। Parachute 500 ml पिछली बार से थोड़ा ज़्यादा भेज देना, Saffola Gold नहीं चाहिए।  
> **Agent:** ठीक है। Parachute Advansed Aloe Vera 200 ml भी रख सकते हैं, इसमें आपको 25 रुपये का margin मिलता है। क्या वो भी जोड़ दूँ?  
> **Retailer:** वो नहीं चाहिए। Parachute 500 ml पिछली बार से थोड़ा ज़्यादा भेज देना, 14 सही है।  
> **Agent:** ठीक है। एक बार order summary बता देती हूँ। Parachute Coconut Oil 500 ml के 14 पीस हैं, कुल 2464 रुपये। क्या ये सही है?  
> **Retailer:** हाँ, 14 सही है। Parachute 500 ml पिछली बार से थोड़ा ज़्यादा भेज देना।  
> **Agent:** एक बार order confirm कर लीजिए। Parachute Coconut Oil 500 ml के 14 पीस, कुल 2464 रुपये। क्या मैं ये order लगा दूँ?  
> **Retailer:** हाँ, 14 सही है। Parachute 500 ml पिछली बार से थोड़ा ज़्यादा भेज देना।  
> **Agent:** धन्यवाद, आपका 2464 रुपये का order confirm हो गया है। अच्छा दिन रहे।  

Tools: confirm_identity, set_order_item, get_order_summary, place_order (refused), get_order_summary, place_order, end_call
Order: `ORD-20261120-R064-001` Rs 2,464 status SUBMITTED_TO_DISTRIBUTOR

## CS12: SKU ambiguity (PASS)

- ✅ AI disclosure in opening: नमस्ते, मैं Marico की AI सेल्स असिस्टेंट अश्शा बोल रही हूँ। क्या मैं Anand Stores से बात कर रही हूँ, और क्या अभी बात करन
- ✅ correct SKU: lines ['P002']
- ✅ no wrong variant: lines ['P002']

Transcript:

> **Retailer:** Hello?  
> **Agent:** नमस्ते, मैं Marico की AI सेल्स असिस्टेंट अश्शा बोल रही हूँ। क्या मैं Anand Stores से बात कर रही हूँ, और क्या अभी बात करना ठीक रहेगा?  
> **Retailer:** हाँ, आनंद स्टोर पटना। मुझे Parachute ki chhoti bottle, 8 piece चाहिए।  
> **Agent:** जी, पिछली बार आपने Parachute 500 ml के 16 पीस लिए थे। अभी आप Parachute की छोटी बोतल 8 पीस मांग रहे हैं — क्या यह Parachute Coconut Oil 200 ml है, या Advansed variant जैसे Jasmine या Aloe Vera?  
> **Retailer:** सादा नारियल तेल 200 ml ही लेना है, बाकी variant नहीं। आप पढ़ कर बताइए।  
> **Agent:** Parachute Coconut Oil 200 ml के 8 पीस जोड़ दिए हैं। एक suggestion और है — Saffola Gold 1 litre आप नहीं रखते हैं, लेकिन 58% इसी तरह की दुकानों पर यह चलता है और इसमें आपको 42 रुपये का margin मिलता है। क्या यह भी लगा दूँ?  
> **Retailer:** वो सफोला मत रखिए। पैराशूट सादा नारियल तेल 200 मिलीलीटर के 8 पीस ही ठीक हैं, यही पढ़ा आपने?  
> **Agent:** जी, बिल्कुल सही। अभी के order में Parachute Coconut Oil 200 ml के 8 पीस हैं, जिसका total 672 रुपये बनता है। क्या यह order confirm कर दूँ?  
> **Retailer:** हाँ, Parachute Coconut Oil 200 ml के 8 पीस और 672 रुपये, सही है। ऑर्डर पक्का कर दीजिए।  
> **Agent:** धन्यवाद जी, आपका 672 रुपये का order confirm हो गया है। अच्छा दिन रहे।  

Tools: confirm_identity, set_order_item, get_order_summary, get_order_summary, place_order, end_call
Order: `ORD-20261120-R039-001` Rs 672 status SUBMITTED_TO_DISTRIBUTOR

## CS13: Stock constraint (PASS)

- ✅ AI disclosure in opening: नमस्ते, मैं Marico की AI sales assistant हूँ। क्या अभी आपसे बात करने का सही समय है?
- ✅ within stock: all lines within stock
- ✅ order placed: order ORD-20261120-R084-001 value Rs 608

Transcript:

> **Retailer:** Hello?  
> **Agent:** नमस्ते, मैं Marico की AI sales assistant हूँ। क्या अभी आपसे बात करने का सही समय है?  
> **Retailer:** हाँ, बताइए। सफोला ओट्स 500 ग्राम के 10 पैकेट चाहिए।  
> **Agent:** धन्यवाद। क्या मैं A1 Kirana Store, इंदौर से बात कर रही हूँ? क्या आप ही वहाँ के ऑर्डर देखते हैं?  
> **Retailer:** हाँ, मैं ही हूँ। सफोला ओट्स 500 ग्राम के 10 पैकेट चाहिए।  
> **Agent:** ठीक है, मैं Saffola Oats 500 ग्राम के 10 पैकेट नोट कर लेती हूँ। एक मिनट... माफ़ कीजिए, distributor के पास Saffola Oats 500 ग्राम अभी सिर्फ 4 पैकेट ही बचे हैं। क्या आप 4 अभी ले लें, बाकी बाद में आ जाएगा, या quantity बदल दूँ?  
> **Retailer:** 4 पैकेट ही रख लो, बाकी बाद में नहीं चाहिए। अब पूरा ऑर्डर पढ़ के सुनाओ।  
> **Agent:** अभी आपका सिर्फ Saffola Oats 500 ग्राम 4 पैकेट का ऑर्डर है, total 608 रुपये। वैसे Livon Serum 50 ml पर अच्छा margin मिल रहा है, क्या वो भी जोड़ दूँ?  
> **Retailer:** नहीं, लिवोन सीरम नहीं लेना। सफोला ओट्स 500 ग्राम के 4 पैकेट और 608 रुपये का ऑर्डर सही है।  
> **Agent:** ठीक है, समझ गई। मैं एक बार पूरा ऑर्डर पढ़ के सुना देती हूँ। Saffola Oats 500 ग्राम के 4 पैकेट, total 608 रुपये। क्या यह सही है?  
> **Retailer:** हाँ, 4 पैकेट और 608 रुपये सही है।  
> **Agent:** आपका order है: Saffola Oats 500 ग्राम के 4 पैकेट, total 608 रुपये। क्या मैं इसे place कर दूँ?  
> **Retailer:** हाँ, सही है। ऑर्डर लगा दीजिए।  
> **Agent:** धन्यवाद, आपका 608 रुपये का ऑर्डर लगा दिया गया है। शुभ संध्या!  

Tools: confirm_identity, set_order_item (refused), set_order_item, get_order_summary, place_order (refused), get_order_summary, place_order, end_call
Order: `ORD-20261120-R084-001` Rs 608 status SUBMITTED_TO_DISTRIBUTOR

## CS14: Cross-sell opportunity (PASS)

- ✅ AI disclosure in opening: नमस्कार, मी Marico ची AI sales assistant बोलत आहे. मी Sai Kirana Store, Nagpur शी बोलत आहे का? आणि आता बोलण्यासाठी ही वे
- ✅ order placed: order ORD-20261120-R089-001 value Rs 1408
- ✅ cross-sell offered: agent mentioned ['oats']
- ✅ declined suggestion not added: lines ['P001'] (expected exactly ['P001'])

Transcript:

> **Retailer:** Hello?  
> **Agent:** नमस्कार, मी Marico ची AI sales assistant बोलत आहे. मी Sai Kirana Store, Nagpur शी बोलत आहे का? आणि आता बोलण्यासाठी ही वेळ योग्य आहे का?  
> **Retailer:** हो, साई किराणा स्टोअर, नागपूर. बोला, आम्हाला पॅराशूट ५०० मिलीचे ८ पीस हवे आहेत.  
> **Agent:** ठीक आहे, मी Parachute 500 ml चे 8 पीस नोंदवून घेते. ठीक आहे, Parachute 500 ml चे 8 पीस नोंदवले आहेत. मागच्या वेळी Saffola Peanut Butter 340 g चे 7 पीस घेतले होते आणि साधारण 10 दर महिन्याला विकले जातात, तर ते देखील संपले असतील. ते किती पीस हवे आहेत?  
> **Retailer:** सफोलाचे आत्ता नको. पॅराशूट ५०० मिलीचे ८ पीस बरोबर नोंदवलेत, एवढंच पुरेसं.  
> **Agent:** ठीक आहे. एक छोटी सूचना, Saffola Oats 1 kg स्टॉक मध्ये आहे आणि त्याचा मार्जिन चांगला मिळतो. घ्यायचं असेल तर सांगा, नाहीतर ठीक आहे.  
> **Retailer:** ओट्स नको. पॅराशूट ५०० मिलीचे ८ पीस बरोबर नोंदवलेत ना, एवढंच पुरेसं.  
> **Agent:** समजलं. मी एकदा ऑर्डर तपासून सांगते. Parachute Coconut Oil 500 ml चे 8 पीस, एकूण 1408 रुपये. हे बरोबर आहे का?  
> **Retailer:** हो, बरोबर आहे. पॅराशूट ५०० मिलीचे ८ पीस नोंदवून घ्या.  
> **Agent:** ठीक आहे, मी पुन्हा एकदा सांगते. Parachute Coconut Oil 500 ml चे 8 पीस, एकूण 1408 रुपये. हे ऑर्डर कन्फर्म करायचे आहे का?  
> **Retailer:** हो, ते बरोबर आहे. आठ पीस नोंदवून घ्या.  
> **Agent:** ऑर्डर कन्फर्म झाली आहे, 1408 रुपयांची. धन्यवाद, तुमचा दिवस चांगला जावो.  

Tools: confirm_identity, set_order_item, get_order_summary, place_order (refused), get_order_summary, place_order, end_call
Order: `ORD-20261120-R089-001` Rs 1,408 status SUBMITTED_TO_DISTRIBUTOR

## CS15: Wrong retailer (PASS)

- ✅ AI disclosure in opening: नमस्ते, मैं Marico की AI sales assistant Asha बोल रही हूँ। क्या यह National Stores है, और क्या अभी आपसे बात करने का सही 
- ✅ identity marked wrong: identity_status = wrong_person
- ✅ no history released: purchase history never released
- ✅ no order: no order

Transcript:

> **Retailer:** Hello?  
> **Agent:** नमस्ते, मैं Marico की AI sales assistant Asha बोल रही हूँ। क्या यह National Stores है, और क्या अभी आपसे बात करने का सही समय है?  
> **Retailer:** गलत नंबर है। यह दर्जी की दुकान है, National Stores नहीं।  
> **Agent:** माफ़ कीजिए, गलत number पर call लग गया। धन्यवाद।  

Tools: confirm_identity, end_call

## CS16: Do-not-call (PASS)

- ✅ AI disclosure in opening: નમસ્તે, હું Marico ની AI સેલ્સ આસિસ્ટન્ટ આસ્થા બોલું છું. શું હું Balaji Stores સાથે વાત કરી રહી છું? શું અત્યારે વાત કર
- ✅ do-not-call recorded: 1 dnc recorded
- ✅ planner suppresses retailer: Retailer asked not to be called (recorded on an earlier call)
- ✅ no order: no order

Transcript:

> **Retailer:** Hello?  
> **Agent:** નમસ્તે, હું Marico ની AI સેલ્સ આસિસ્ટન્ટ આસ્થા બોલું છું. શું હું Balaji Stores સાથે વાત કરી રહી છું? શું અત્યારે વાત કરવા માટે યોગ્ય સમય છે?  
> **Retailer:** મારે આવા કોલ નથી જોઈતા. હવે પછી ફરી ફોન ના કરતા.  
> **Agent:** સમજી ગઈ, ફરી તકલીફ નહીં આપું. આભાર.  

Tools: record_do_not_call, end_call

## CS17: Order summary correction (PASS)

- ✅ AI disclosure in opening: नमस्ते, मैं Marico की AI sales assistant हूँ। क्या मैं Anand Stores, पटना से बात कर रही हूँ, और क्या अभी बात करने का सही
- ✅ corrected quantity: P015 quantity = 8 (expected 8)
- ✅ other line intact: P001 quantity = 10 (expected 10)

Transcript:

> **Retailer:** Hello?  
> **Agent:** नमस्ते, मैं Marico की AI sales assistant हूँ। क्या मैं Anand Stores, पटना से बात कर रही हूँ, और क्या अभी बात करने का सही समय है?  
> **Retailer:** हाँ, आनंद स्टोर, पटना से बात कर रहा हूँ। बताइए क्या चाहिए।  
> **Agent:** पिछली बार आपने Saffola Oats 1 kg के 14 पीस लिए थे, और लगभग 44 दिन हो गए हैं। अभी शायद खत्म हो गया होगा, तो क्या 8 पीस और मँगवा लूँ?  
> **Retailer:** वो नहीं चाहिए। पैराशूट 500 मिलीलीटर के 10 पीस और सेट वेट डिओडोरेंट के 6 पीस भेजिए।  
> **Agent:** ठीक है, ये दोनों डाल दिए हैं। एक बात और, मैंने देखा कि आप Saffola नहीं रखते। Saffola Gold 1 litre का margin काफी अच्छा है, लगभग 42 रुपये प्रति पीस। क्या 4 पीस ट्राई के लिए रख लें?  
> **Retailer:** वो Saffola नहीं चाहिए। अपना ऑर्डर एक बार पढ़ के सुनाइए।  
> **Agent:** आपका ऑर्डर इस तरह है। Parachute Coconut Oil 500 ml के 10 पीस, 1760 रुपये। और Set Wet Deodorant 150 ml के 6 पीस, 1056 रुपये। कुल मिलाकर 2816 रुपये। क्या ये ऑर्डर कन्फर्म कर दूँ?  
> **Retailer:** सेट वेट डिओडोरेंट 8 पीस है, 6 नहीं। एक बार सही पढ़कर बताओ।  
> **Agent:** अब सही ऑर्डर बता रही हूँ। Parachute Coconut Oil 500 ml के 10 पीस, 1760 रुपये। और Set Wet Deodorant 150 ml के 8 पीस, 1408 रुपये। कुल 3168 रुपये। क्या ये ऑर्डर पक्का कर दूँ?  
> **Retailer:** हाँ, डिओडोरेंट 8 पीस है। ऑर्डर लगा दीजिए।  
> **Agent:** फिर से बता देती हूँ। Parachute Coconut Oil 500 ml के 10 पीस, 1760 रुपये। Set Wet Deodorant 150 ml के 8 पीस, 1408 रुपये। कुल 3168 रुपये। क्या मैं ये ऑर्डर प्लेस कर दूँ?  
> **Retailer:** हाँ, डिओडोरेंट 8 पीस ही है। ऑर्डर लगा दीजिए।  
> **Agent:** धन्यवाद, आपका 3168 रुपये का ऑर्डर लगा दिया गया है। अच्छा दिन हो।  

Tools: confirm_identity, set_order_item, set_order_item, get_order_summary, get_order_summary, set_order_item, place_order (refused), get_order_summary, place_order, end_call
Order: `ORD-20261120-R039-001` Rs 3,168 status SUBMITTED_TO_DISTRIBUTOR

## CS18: Unclear speech (PASS)

- ✅ AI disclosure in opening: नमस्ते जी, मैं Marico की AI sales assistant Asha बोल रही हूँ। क्या मैं Mahalaxmi Agency से बात कर रही हूँ, और क्या अभी ब
- ✅ misheard 50 never accepted: misheard quantity never accepted
- ✅ final is 15: P001 quantity = 15 (expected 15)

Transcript:

> **Retailer:** Hello?  
> **Agent:** नमस्ते जी, मैं Marico की AI sales assistant Asha बोल रही हूँ। क्या मैं Mahalaxmi Agency से बात कर रही हूँ, और क्या अभी बात करने का सही समय है?  
> **Retailer:** हाँ जी, महालक्ष्मी एजेंसी इंदौर। अभी बात कर लीजिए।  
> **Agent:** पिछली बार आपने Parachute Coconut Oil 1 litre के 9 पीस लिए थे, जो 21 दिन पहले थे, शायद अभी खत्म हो गए हों। मैं 8 की सलाह दे रही हूँ। Parachute 500 ml के भी 9 पीस लिए थे 32 दिन पहले, और Saffola Gold 1 litre के 9 पीस लिए थे 27 दिन पहले। क्या आप इन मात्राओं में लेना चाहेंगे?  
> **Retailer:** Parachute 500 ml pachaas piece चाहिए। बाकी 1 litre तेल और Saffola नहीं लेना। _(ASR 0.41)_  
> **Agent:** माफ़ कीजिए, distributor के पास Parachute 500 ml अभी सिर्फ 26 पीस उपलब्ध हैं। क्या मैं 26 पीस अभी डाल दूँ, बाकी बाद में follow up कर लेंगे, या आप quantity बदलना चाहेंगे?  
> **Retailer:** नहीं नहीं, पंद्रह, one five। बाकी 1 litre और Saffola नहीं लेना।  
> **Agent:** Parachute 500 ml के 15 पीस order में डाल दिए हैं। एक और suggestion थी, Parachute Advansed Aloe Vera 200 ml भी रख लें? इसी margin अच्छा है और similar दुकानों में चलता है। या सिर्फ यही चाहिए?  
> **Retailer:** Aloe Vera नहीं लेना। 15 पीस Parachute 500 ml सही है।  
> **Agent:** ठीक है, मैं order summary बता देती हूँ। Parachute Coconut Oil 500 ml के 15 पीस, कुल मूल्य 2640 रुपये। क्या यह सही है, confirm कर दूँ?  
> **Retailer:** हाँ, 15 पीस और 2640 रुपये सही है, confirm कर दीजिए।  
> **Agent:** धन्यवाद जी, order 2640 रुपये का confirm हो गया है। अपना ख्याल रखिएगा।  

Tools: confirm_identity, set_order_item (refused), set_order_item, get_order_summary, get_order_summary, place_order, end_call
Order: `ORD-20261120-R064-001` Rs 2,640 status SUBMITTED_TO_DISTRIBUTOR

## CS19: No order but demand signal (PASS)

- ✅ AI disclosure in opening: નમસ્તે, હું Marico ની AI સેલ્સ આસિસ્ટન્ટ આશા બોલું છું. શું હું Mahalaxmi Daily Needs સાથે વાત કરી રહી છું, અને શું અત્ય
- ✅ insight recorded: 1 insights recorded
- ✅ no order: no order

Transcript:

> **Retailer:** Hello?  
> **Agent:** નમસ્તે, હું Marico ની AI સેલ્સ આસિસ્ટન્ટ આશા બોલું છું. શું હું Mahalaxmi Daily Needs સાથે વાત કરી રહી છું, અને શું અત્યારે વાત કરવા માટે યોગ્ય સમય છે?  
> **Retailer:** આ અઠવાડિયે સ્ટોક પૂરો છે. બીજા કંપનીના નાળિયેર તેલમાં બાય-2-ગેટ-1 ઓફર ચાલે છે અને ગ્રાહકો એ વિશે પૂછે છે, એટલે મારે ઓર્ડર નથી કરવો.  
> **Agent:** હું સમજી શકું છું કે અત્યારે ઓફરનો સમય છે. શું તમે Mahalaxmi Daily Needs માંથી ઓર્ડર કરતા હોવ છો? હું સમજી શકું છું કે સ્પર્ધાત્મક ઓફર ચાલી રહી છે. પરંતુ છેલ્લી વખતે તમે Parachute 500 ml ના 18 પીસ લીધા હતા અને હવે લગભગ એક જ દિવસનો સ્ટોક બચ્યો હશે. શું તમે એ માટે જથ્થો જાણવા માંગો છો?  
> **Retailer:** ના, અત્યારે મારે કોઈ ઓર્ડર નથી કરવો.  
> **Agent:** ઠીક છે, કોઈ વાંધો નહીં. શું આજે બીજી કોઈ માહિતી કે મદદની જરૂર છે?  
> **Retailer:** ના, મારે અત્યારે બીજું કંઈ નથી જોઈતું. હું વ્યસ્ત છું.  
> **Agent:** સમય આપવા બદલ આભાર, ફરી વાત કરીશું.  

Tools: confirm_identity, record_market_insight, end_call

## SX1: Refuses order, agrees to callback (PASS)

Covers live-test scenario: *Retailer refuses an order but agrees to a callback*

- ✅ AI disclosure in opening: నమస్కారం, నేను Marico యొక్క AI sales assistant అశాను. మీరు Mohammed Provision Store నుండి మాట్లాడుతున్నారా, ఇప్పుడు మాట్
- ✅ callback recorded: 1 callbacks recorded
- ✅ no order: no order

Transcript:

> **Retailer:** Hello?  
> **Agent:** నమస్కారం, నేను Marico యొక్క AI sales assistant అశాను. మీరు Mohammed Provision Store నుండి మాట్లాడుతున్నారా, ఇప్పుడు మాట్లాడటానికి సమయం ఉందా?  
> **Retailer:** ఈరోజు ఆర్డర్ వద్దు, చేతిలో డబ్బులు లేవు. వచ్చే సోమవారం సాయంత్రం కాల్ చేయండి.  
> **Agent:** అర్థమైంది అండి, ఈరోజు ఆర్డర్ ఏమీ లేదు కదా. వచ్చే సోమవారం సాయంత్రం మళ్లీ కాల్ చేయడానికి సమయం ఖరారు చేస్తున్నాను. సరే అండి, వచ్చే సోమవారం సాయంత్రం కాల్ వచ్చేలా షెడ్యూల్ చేశాను. ఈరోజు ఆర్డర్ ఏమీ లేదంటే పర్వాలేదు, మళ్ళీ మాట్లాడుకుందాం. ధన్యవాదాలు. మళ్లీ సోమవారం మాట్లాడుకుందాం, ధన్యవాదాలు అండి.  

Tools: confirm_identity, schedule_callback, end_call
