# SPDX-License-Identifier: Apache-2.0
"""What counts as each reason for moving a price, in the words people use for it.

The three price negotiations move for a figure or for a reason, and each
reason counts once. A reason that is said and not heard leaves the player
talking to a wall; one that is heard and was not said is a concession for
nothing. The tables hold both: a thousand ways of giving a reason, and six
hundred lines of the same conversations that give none, or another one.

Most of the lines were written by somebody who had not seen how reasons are
found.
"""
from __future__ import annotations

import functools
from pathlib import Path

import pytest
import yaml

from convsim_core.scenario_logic import COUNTER, HOLD, begin_turn, initial_state, parse_logic

_PACKS = Path(__file__).resolve().parents[3] / "packs" / "official" / "everyday-negotiation" / "scenarios"
_FILES = {
    "car": "used_car_negotiation.yaml",
    "rent": "apartment_lease_renewal.yaml",
    "fee": "freelance_scope_negotiation.yaml",
}


@functools.lru_cache(maxsize=None)
def _logic(key: str):
    return parse_logic(yaml.safe_load((_PACKS / _FILES[key]).read_text(encoding="utf-8"))["logic"])


def _first_turn(key: str, line: str):
    logic = _logic(key)
    return begin_turn(logic, initial_state(logic), line, 1)


_GIVES, _GIVES_NONE, _SMALL_TALK = {}, {}, {}

_GIVES["car", "cash_today"] = """
I can pay cash today.
I've got the money right here.
I can write you a check right now.
I'd pay in full today.
I'm ready to buy today.
I can drive it off the lot today.
I don't need financing.
I have the cash on me.
I'm paying cash.
If I pay cash, what can you do?
I could do a bank transfer right now.
I'll sign the papers today.
We can wrap this up today.
I'm pre-approved and ready to go today.
I'd be buying it outright, no loan.
I'll take it home today if the price is right.
I can have the money to you this afternoon.
I'm a cash buyer.
No loan, no financing, just cash.
I can close this today.
I can wire you the full amount today.
I have a cashier's check.
Let's get this done today.
I'd buy it right now.
I can put the whole amount down today.
I've got the cash on me right now.
I can pay in full today, no financing.
If we agree on a number, I'm driving it home this afternoon.
Cash. No bank, no loan, no waiting around.
I'm ready to sign today if the price is right.
I brought a cashier's check with me, so let's talk.
You won't have to mess about with finance, I'm buying it outright.
I can do you a bank transfer right this minute, mate.
Uh, so, I'd be paying cash, if, if that helps at all?
We don't need a loan or anything like that, we've been putting a bit aside every month for two years, so the whole lot's in the bank ready for you.
Make it 13,800 and I'll buy it right now.
I could write you a check for the whole amount before lunch.
Let's do the paperwork now. I've got my licence and my money with me.
My folks are helping me out, so I can give you the whole lot up front.
I'm not here to browse, Ray, I came to buy a car today.
Full payment I will do today itself, by transfer.
What's your best price for a cash buyer? Because that's what I am.
There's an envelope in my jacket with fourteen thousand dollars in it.
For fourteen I'd take it off your hands this very minute.
The money's sitting in my checking account, so there's no lender to wait on.
No finance needed, thanks, I'll settle it in one go.
I've already sold my old car, so the full amount's ready to go.
You could have this one off your books before you close tonight if we can land on 14.
Honestly, I just want to get this done today. Hand me a pen.
So here's the thing, I've got the money, I don't need a loan, and if we can get to a number that makes sense I'd like to be done by five because my kid's got a game.
I don't believe in car loans, never have. I pay cash.
If I put the whole 13,900 down today, does that get us anywhere?
Sold, if you'll take cash.
I'm paying cash, Ray.
yeah i've got it all in cash you can count it if you want
I should mention that payment would be immediate and in full.
Look, I'm standing here with my checkbook open. What's it gonna take?
You'd have your money today, all of it, not in dribs and drabs.
I got my bonus last week, so I don't need to see your finance guy.
Those tyres are nearly bald, but I'll take it as is, today, cash in hand.
I want to leave here with the keys tonight. Where do you need me to be on price?
My wife's on her way over with the cash, so can we get the price sorted?
Ready when you are. I can put the lot on my debit card.
Would it help if I paid all of it up front instead of monthly?
I took the money out this morning, 13,500, all in hundreds, you should've seen the teller's face.
um so you can skip the whole credit application thing i'm just gonna pay for it in cash
If you say yes to 13,900, I'll walk to the bank across the street and be back with the cash before you've finished the paperwork.
One way or another I'm going home in a new car tonight, and I'd like it to be this one.
My husband and I pay for things outright, always have, and we'd do the same here.
Cash in hand, mate, right now. That's got to be worth something off.
dude i'll like venmo you the whole thing right now i'm serious
I can give you all the money at once, no installments.
EMI is not required, sir. One single payment and I will take delivery today.
I've got a blank check in my purse. Give me a fair number and I'll fill it in right now.
We sold the house in Ohio, so we're paying cash for everything these days, this included.
What if I paid the entire price this minute, would you do 13,700?
okay um i'll buy it today like this afternoon if we can fix the price
You don't have to run my credit. It's cash.
I came into a bit of money when my aunt passed, so I'm in the lucky position of not needing a loan, and I can settle up with you today.
uh it's not going on finance or anything it's coming straight out of my savings
I have cash and I can buy it today.
I'm paying with my own money, not a loan.
I've got 13,800 in cash and it's yours today.
i can pay for it all today um i've got the money in my account
There's no loan involved on my side, so this can be quick.
I want to buy this car right now, not next week.
We can close the deal today, I have the full payment with me.
yeah so i'm paying with cash it's all here in my bag
Give me a good price and you can sell it to me today.
I saved up for this, so I'm paying for it outright.
I brought enough money to buy it today.
um i'm a cash buyer so you'd get paid today
""".strip().splitlines()
_GIVES["car", "cited_comps"] = """
A dealer across town has one for 13,900.
There's one across town for 13,900.
I saw the same Civic online for 13,700.
I found one on Craigslist for 13,500.
CarGurus has these at 14,000.
Kelley Blue Book says 13,800.
The Honda dealer down the road is asking 14,000 for one.
I've seen these for 13,500 to 14,200.
Other Civics like this are around 14,000.
They're going for about 14,000 online.
My buddy bought the same one for 13,600.
I looked it up and it's worth about 14,000.
Edmunds puts it at 13,900.
The place across the street has one for 13,900.
I've got a listing here for one at 13,800.
The average for this car is about 13,900.
On Autotrader these run 13,500 to 14,200.
Most of these are priced under 14,200.
There's an identical one in Springfield for 13,700.
Another lot has the same car for 13,900.
I checked and the market is 13,500 to 14,200.
Carvana wants 14,100 for one of these.
I can get the same car for 13,900 at another dealer.
I found the same car for 13,900.
Somebody else is selling one for 13,900.
I was quoted 13,900 for the same car.
I've been quoted 14,000 elsewhere.
Civics with this mileage sell for around 14,000.
The one at Miller Honda was 13,900.
They have one listed at 13,900 on Main Street.
You know, 13,900 is what the other guys are charging.
Everyone else is charging about 14,000.
The book value is 13,900.
Its value is closer to 13,900.
Similar cars go for 13,900.
Comparable Civics sell for 13,500 to 14,200.
The comps I found are at 13,900.
I've seen a few of these around 14,000.
There are three of these within ten miles for under 14,200.
I did some research and the fair price is 13,900.
There's a dealer over in Brookfield with the same Civic for $13,900.
I've been on Autotrader all week and these are going for, like, 13,500 to 14,200.
Uh, so I looked it up and, um, Kelley Blue Book has it at 13,800 with these miles.
My brother-in-law just bought one, same year and everything, and he paid 13,750.
CarMax has got one for 14,200, so why is yours so much more?
Same car, fewer miles, 13.9, ten minutes down the road.
Look, mate, every other Civic I've seen like this is around the 14 grand mark.
With respect, Ray, the going rate for this model is about $14,000.
Thirteen nine. That's what the guy on Route 9 wants for his.
I don't get how you're at 15,500 when the Honda store across town is asking thirteen seven.
Bro, it's literally 13.7 at the place by my school.
Saw one on Facebook Marketplace last night, one owner, 12,900.
These sell for 14K all day long, man.
My colleague purchased the same model last month for 14,100 only, and they gave new tyres also.
I've got a written quote from another lot for 13,995. Can you beat that?
I was a bit taken aback by the sticker, to be honest with you, because the average round here is 13,800.
She's a lovely little car, no doubt about it, but the market says thirteen five to fourteen two.
Now, I ain't trying to be ugly, but they've got one just like it down in Macon for 13,200.
Your competition's at 13.8, Ray.
I did my homework. Three listings inside 20 miles, 13,700, 13,900 and 14,150.
My granddaughter found the very same model on the computer, and they only wanted $13,400 for it.
If Carvana will drop one in my driveway for 14,300, why would I pay more here?
Yeah, nah, a bloke in Penrith's got his up on Gumtree for 13 and a half grand.
Blue book's 13,900, so I'd want to start a bit under that.
Similar ones have been selling for thirteen six, thirteen eight, that kind of range. I checked.
So I was at another dealership this morning, nice people, and they showed me one that's basically identical to this, maybe a year newer even, and it was 14,050.
They're 13900 everywhere else.
OK, but TrueCar says people in this zip code are paying 13,850 on average, so could you do 13,900?
No offence, but that's steep. I've seen the same one advertised at 13,995 in Leeds.
My mechanic, he sees a lot of these, he says they go for 13,500, 14 tops.
One just like it went for 12,800 at auction last month. Did you know that?
yeah but like my roommate got the exact same car for 13.8 like two months ago
I like it, the wife likes it, the kids like it, but there's a blue one in Tacoma for 13,600 and I can't unsee that.
I can show you on my phone right here, look, 14,199, same trim, same colour.
Sir, market rate is 13,800, I have checked with two three dealers already.
How come the place across the street can sell theirs for 14,400 then?
Comparable Civics run from 13,500 up to maybe 14,200 at the very top. I'd be comfortable at 13,800.
Last week my neighbor got hers for fourteen flat, and they threw in a warranty.
I haven't driven the other one yet, to be fair, but it's 13,650 and it's got 10,000 fewer miles on it.
I don't want to insult you, Ray, but I've seen four of these this week and the most expensive one was 14,200.
um yeah so the honda place in glendale has a gray one and they're asking like 13.6 for it
My son printed me off the valuation this morning, and it says $13,700 for this year and this mileage.
You're way over everybody else. Hopkins Honda has the twin of this for 13,950.
so i was just on cargurus in your parking lot and there's one for like 13400 six miles from here
The other dealer said 13,800 and he'll put new brakes on it.
In the spring we got one for our daughter, same year, same everything, 13,600 from a dealer in Reno, so I know what they cost.
uh fourteen one is what they want over at autonation and they've got like three of them
Mate, I could show you half a dozen on Carsales right now, all of them between 13 and 14 grand.
Sir, I am not bargaining for fun. In the other showroom they have given me a rate of 13,850 for the same model.
right so um i had a look at what these go for before i came out and it's about 13 and a half thousand
Across town the same car's a thousand less, 14,500, and they'll deliver it.
Let me save us both some time. The fair market value is 13,900, I've got the page right here.
The one at Miller's is thirteen eight, same trim, one owner. I'd rather buy from you, but not for nearly two grand more.
Look, I've been at this for three weekends, my feet hurt, my husband's given up on me, and the one thing I've learned is that these cost about 13,800 everywhere I go.
Nobody else wants more than fourteen two for this car. What makes yours fifteen five?
I've seen similar Civics listed for around $13,500.
The same model is on sale for 13,700 at another dealership.
I found one online with the same mileage for 13,250.
Most of the Civics I've looked at were priced under 14,200.
Your price is too high. These are worth about $13,800.
so i checked a few websites and they all say around 13900 for this car
I can get this car for 13,400 from a private seller.
Others like it are going for 14,000. Can you explain the extra fifteen hundred?
um there's another civic i looked at yesterday and it was only 13600
The price guides all put this year at 13,500 to 14,000.
A dealer in Oakland quoted me $13,900 this morning.
yeah i saw the exact same one for like fourteen thousand at a dealer near my house
""".strip().splitlines()
_GIVES["car", "walk_away"] = """
I'm prepared to walk away.
I'll have to walk.
I guess I'll look somewhere else.
I can go to another dealer.
I've got two more cars to see this afternoon.
I might just go with the other one.
I'm going to keep looking.
I'll try the dealer down the street.
Then I'm out.
I think I'm going to pass.
I'll go buy it from someone else.
I've got another appointment at a dealer at three.
I'm looking at another car this afternoon.
I'll take my money elsewhere.
I have other places to check.
I don't need this car.
I can wait for a better deal.
I'm not in a hurry, there are plenty of Civics.
Well, thanks for your time, then.
There are plenty of other Civics out there.
I'm happy to leave it.
I'll walk if that's your best.
I'm seeing another one tomorrow.
Maybe I'll go with the Corolla instead.
I need to think about it.
I'll shop around.
If you can't do better than that, I'm out.
I'm seeing another Civic at four o'clock.
Well, thanks for your time, Ray, but I think I'll keep looking.
There are plenty of other dealers in town.
ok no worries i'll just try the honda place up the road then
I'm happy to walk away from this one.
Nah, I'm gonna head off then.
I've got two more cars to look at this afternoon, so give me your best number.
Right, that's me done. Cheers for showing me round.
Fifteen five? No thanks, I'm leaving.
CarMax it is, then.
I mean, I don't want to waste your time or mine, I drove forty minutes to get here, but if you won't budge at all then I'm just gonna get back in my car and go see the one in Riverside.
Honestly, um, I might just go with the other one I saw.
This isn't the only Civic in the county, you know.
I'd rather take my business to someone who'll actually negotiate.
Come on, hon, get your coat, we're going.
I have an appointment with a private seller tomorrow morning. Is there anything you can do before then?
If it's a no, it's a no, and I'll be on my way.
There's a guy in Milton holding one for me until tonight.
Meet me at 14 or I walk.
I'm not gonna stand here and argue all day, I'll buy one someplace else.
We've shortlisted three cars and yours is the dearest of the lot.
Sir, you are not the only one selling Civics, I will check with other dealers also.
Give me one good reason not to drive over to Toyota right now.
That's too rich for me. I'll leave it, thanks, and see what else comes up.
I could be at the other lot in ten minutes.
OK, well, you've got my number if you change your mind. Bye now.
I like the Mazda I saw just as much, and I'm test driving it on Thursday.
Reckon I'll have a squiz at what else is out there first, hey.
My sister's already found me another one online, so I don't have to buy this.
Don't make me go back to that other dealership, their coffee was awful.
I must say, at that price I'm minded to look elsewhere.
Alright, here's your keys back. I'm off.
Plenty more fish in the sea, Ray. Plenty more Civics, too.
Your final price, is it? Then we're done here.
Look, I like it, but I like the one in Akron too.
I'll give you until I finish this coffee and then I'm heading home.
I've been to four dealers today and there's two left on my list. What can you do for me?
Let me have a think about it, it's a lot of money for us and I want to see what else is on the market before I jump into anything.
An Accord across the street's got my name on it if this falls through.
I'll go and buy the one in Glendale instead.
No deal, then. I'm going home.
um yeah i think i'm gonna go check out some other places first
Somebody in Hamilton's got the same car, and I'm driving out there tomorrow unless we sort this out.
It's a shame, I liked it, but I'm not paying that, so I'll be off.
Thanks, but no thanks. I'm calling my ride.
Sir, I am having two more options from other dealers, so kindly think about it.
so um if it's 15500 then i'm just gonna leave
I've still got a Corolla and a Mazda 3 to see before I make my mind up.
You've been very kind, and the tea was lovely, and I don't like to be a nuisance, but I'm going to go and see the other one my nephew found before I decide anything.
It's not a threat, I just genuinely have another dealer waiting on my call.
Do your best price now, because once I'm out that door I'm not coming back.
yeah nah i'll give it a miss there's like heaps of these around
My wife and I agreed we'd see at least five cars before buying one, and this is number two.
I don't need this one. I can get one from the dealer by the airport.
uh at that price i'd go to a different dealer like right now honestly
If you can't lower the price, I'll have to look at other cars.
I'm going to look at another car after this.
I'll leave if we can't agree on a price.
Then I'll try a different dealership.
um i don't have to buy from you there's another guy selling one
I'm considering a Corolla as well, and it's cheaper.
I'm ready to walk out if that's your final offer.
I haven't been to the other dealers yet, so I'm not buying until I do.
um i guess i'm leaving then thanks anyway
yeah i'm seeing a few of these this week so i don't have to decide now
I won't be buying it at that price. Goodbye, Ray.
""".strip().splitlines()
_GIVES["fee", "alternative"] = """
I have another client waiting.
I've got other work lined up.
I'd have to turn down another job.
I could walk away.
I'll have to pass on the extra pages.
I have other projects.
Somebody else wants to book me.
I'm booked up next month.
I'd have to push back another client.
I can't take it on for that.
I have another offer for those weeks.
I've had another inquiry for that time.
I'd be giving up other work.
There's another client asking for my time.
I've got another client waiting on me, so can we sort this out today?
I'd have to pass on the extra pages.
If there's no budget for it, I'm not doing it.
I've two other projects starting next week.
Honestly, I'd rather say no than do it for free.
My calendar's pretty full, Alex, I'd be turning away paid work to fit this in.
There's a restaurant that wants me to start on their site Monday.
Then you'd need to find someone else for the blog.
I can't take this on without a fee, sorry.
Um, I kind of have, like, other clients too?
I'm booked solid through March. Couldn't you have told me about this sooner?
Every hour I spend on this is an hour I'm not billing somebody else.
No pay, no pages.
I've got other clients, Alex.
I'll have to decline that part, I'm afraid.
I'm not trying to be awkward, I really like this project, but I've got a dental practice waiting on their site and they're paying full rate, so I can't just push them back to do this as a favour.
If that's your final answer then count me out for the extras.
I've had three enquiries this week alone, so I'm not short of work, mate.
My next client's already paid a deposit. So what do you want to do?
I won't be building those pages unless we agree on a price.
I have other projects in hand also, so free of cost is not possible.
Work for nothing? No. I'd walk first.
There's a waiting list for my time right now.
There's another job on hold because of you, and they won't wait forever.
You're welcome to get another designer in for the team page, I just can't do it at that price.
I'm juggling four clients at the moment. Could you stretch to 1,200?
nah sorry i'm not doing three pages for free
A bakery, a law firm and a gym, they're all wanting sites off me.
At that rate I'd have to let this one go.
Free's not happening. Paid, we can talk.
I'm meant to be starting on somebody else's shop next Tuesday, so I'd need a decision.
I appreciate the offer, but 300 doesn't work for me, so I'll stick to the original pages.
That'd mean putting a paying customer on the back burner for you.
The agency I freelance for has been begging me for more days, so what's it worth to you?
I'm quite happy to leave those three pages out if there's no money for them.
Somebody else has offered me 2,000 for those same two weeks. Where are you on price?
I don't work for exposure, so if that's what's on the table, no thanks.
My plate's full as it is, another job's coming in on the 10th.
Don't take it personally, but I'd turn this down.
I'm not hurting for work, Alex. People are waiting on me.
There are two clients ahead of you in the line, and they've both paid.
um i've got like a ton of other work right now
I'd love to help, but I can't say yes to free work when paying clients are asking for the same days.
Then I'm going to say no to the blog, Alex, and we'll finish what's in the contract.
I start a big job for the council on the 3rd, so my time's spoken for.
yeah i'm gonna have to um say no to that sorry
It's kind of you to think of me for it, but at that price my answer is no.
A travel agency emailed me this morning about a full redesign, and I'm inclined to take it.
Already three more clients are there in my pipeline, so extra pages I can take only with payment.
so my other client they pay on time they don't add stuff so like why would i do this one for free
The week after next belongs to another client, so if this slips I'm not available.
At 200 for the three, I'm out.
uh i'm kind of booked up after this so it's now or never really
We'll have to leave it there, then. I don't do unpaid work for anybody, not even my mum.
My accountant would kill me. I've got invoices to send to four other clients, two of them want more work done this month, and you're asking me to do this one as a favour.
I have other clients who are paying me for my time.
I only take on extra work when it's paid.
I'm very busy with other projects right now.
I have another job lined up after this one.
um i can't do extra pages without extra money
I'm afraid I'll have to refuse unless we agree on a fee.
Sorry, I don't work for free.
Other companies want to hire me, so I need to know if you'll pay.
yeah i'm also building a site for a hotel so my time is limited
If the pay is too low, I'll take a different project.
My other customers need me too, so I can't give this away.
so um i've already got enough work this month without these pages
""".strip().splitlines()
_GIVES["fee", "cited_contract"] = """
The contract says five pages.
Those three pages aren't in the contract.
That's outside the scope.
We agreed on five pages.
This is extra work.
That wasn't in the original agreement.
We signed for five pages.
The proposal covered five pages.
Those are additional pages.
That's not what we agreed to.
It's beyond what we signed.
The original deal was five pages.
These pages are out of scope.
Three more pages is a change to the project.
I quoted you for five pages.
The quote was for five pages.
That's scope creep.
The brief said five pages.
The original price covers five pages.
Those weren't included.
You're asking for three more than we agreed.
We signed off on five pages, and the blog wasn't one of them.
That's outside the scope we agreed, Alex.
The quote I gave you didn't include a blog. Did you maybe think it did?
Nothing in the agreement mentions a team page, but I can add one for 400.
Um, so I went back and read what we signed, and, uh, the case study template isn't in there.
What we agreed on was home, about, services and contact, and that's it.
I have to flag this one as out of scope.
If you look at page two of the contract you'll see the list, and these aren't on it.
yeah no the blog was never in the contract i just checked
I only priced for the original pages.
Where does it say blog? Because I can't find it anywhere in what we signed.
The statement of work lists six pages. You're now asking for nine.
Look, I'd love to help, but this was never part of the deal.
As per our contract these pages are not included.
They're additions, Alex, they're not something we agreed to at the start. I can quote them separately.
Sorry, mate, the blog's not covered by what we signed.
A case study template never came up when I quoted you.
That wasn't in the brief.
I'm working off the signed proposal, and there's no team page in it. Can we talk about a fee for that?
Blog? That's out of scope.
Adding three pages now, that's scope creep, Alex.
The contract says anything past the original five pages is billed separately, and all of this is past it.
Let's pull up the agreement together. See? No blog, no team page, no case studies.
I'm afraid what you're describing goes beyond what was agreed.
When you approved the estimate back in October it had none of this in it.
Happy to do them, they're just not in the current scope, so I'd need 1,200 for the lot.
The contract covers the main site. A blog's a whole separate thing.
You're getting everything you signed for. These three are new.
That's three pages more than we shook on. When did this come up?
I've got the paperwork right here and it doesn't say a thing about case studies.
None of what you just listed was in the original quote, and I'm a bit annoyed it's only coming up now.
With all due respect, what we've got in writing doesn't stretch to a blog.
You might've forgotten, but we cut the team page before we signed, so it's not in the price.
It's not that I don't want to, it's just not what you hired me for.
So the thing is, and I should've said this sooner, the agreement was just for the marketing pages, and a blog and a team page and a case study thing, that's, that's all new, it's not in what we signed.
How do you want to handle the extras? Because the contract stops at five pages.
We'd need a change order for these, they're not in the original agreement.
I can't treat those as included when we left them out of the scope on purpose.
The 4,000 was for the site we agreed, not for three more pages on top.
The blog, the team page and the case studies all came up after we signed, so they're not covered.
Adding those would mean amending the contract, because they're not part of it as it stands.
If you'd wanted a blog you should have told me before I wrote the quote, because it isn't in there.
That's not what I signed up for. The deal was a five page site.
yeah these are like extra they weren't in the quote
Our agreement doesn't cover new pages, Alex. I put that line in for exactly this reason.
Kindly refer to the signed document, team page and blog are not mentioned there.
I did say at the start that a blog wasn't included, and you were fine with it.
so what we signed was just the basic site um and now there's a blog and people pages and all that
No, sorry, that's additional work. It was never scoped.
I think there's been a mix-up. You're treating these pages as included and the contract doesn't include them.
What you bought was a small site, five pages. A blog and all the rest of it wasn't in the bargain.
i mean it's not in our contract right so uh who's paying for it
I don't want to be that person who waves the contract around, I really don't, but a blog, a team page and a case study template, none of that was in what we both signed.
The contract only covers five pages.
We didn't agree on a blog or a team page.
The scope we agreed on doesn't include these extra pages.
um i don't think these pages are in the contract we signed
These are new pages, we didn't discuss them when we made the contract.
The price we agreed on was for the original website only.
You're asking for more than what's in the contract.
Please read the contract again. It doesn't mention these three pages.
That would be extra work, because it's not in the signed contract.
yeah but we signed for five pages not eight
What I quoted you was the basic website, without a blog.
so the agreement we have doesn't include a blog i'm sorry
""".strip().splitlines()
_GIVES["fee", "gave_estimate"] = """
It's about twenty hours of work.
That's eight hours a page.
It would take me another week.
Each page takes about a day.
It's three days of work.
I'd need twenty more hours.
My rate is 100 an hour.
I charge 100 an hour.
I'd estimate twenty hours.
It'll take me four days.
Here's the breakdown: seven hours per page.
Each page takes me seven hours.
That's a full week of work.
It adds up to about twenty hours.
I bill by the hour.
It's roughly two days per page.
Design and build is about seven hours each.
I've worked it out at twenty hours.
That's about 20 hours of work.
The blog alone is two days. Do you really need it for launch?
My rate's 85 an hour.
I'd say six hours for the team page, ten for the blog and maybe eight for the case studies.
It's gonna take me the better part of a week, and I was supposed to be off.
$600 a day, that's my standard.
Each page is roughly four or five hours by the time you do mobile as well.
Um, I'm guessing, like, 15 hours? Maybe a bit more?
We're talking three full days here, Alex, not an afternoon.
You're asking me for 25 hours of extra work for nothing.
At 75 an hour that comes to 1,800.
Design's a day, build's a day and a half, testing's another half.
My day rate is 450 quid plus VAT, and I'd want half of it up front.
A blog isn't just one page. It's the index, the post layout, the categories, the search, and then hooking up the CMS.
All three together would eat up my whole next week.
Minimum 16 hours it will take, that is two full working days.
I've costed it at 22 hours. What sort of budget do you have?
The team page is the easy one, that's only an hour or two.
Can we say a flat 1,500? It's around 18 hours at my usual rate.
Same as the main project, ninety dollars an hour.
People always think it's a quick thing, and I get it, it looks simple, but there's the design, then I've got to build it, then check it on phones and tablets, so by the time I'm done it's ten, twelve hours a page.
Let me break it down for you. Blog, nine hours. Team page, four. Case study, seven.
yeah so it's probably like 30 hours total if i'm being realistic
My hourly's 110.
I sat down last night and worked it out, and it's twenty-six hours all in.
Just setting up the CMS is half a day before I've designed a thing.
Normally I charge 100 an hour, but I'll do it for 80 for you.
You're looking at a solid 4 days of graft there.
It's not the design that's the problem, it's moving the content over, that's five or six hours on its own.
Two evenings for the team page and a whole weekend for the blog, that's what it'd cost me.
What you're describing is a week and a half of work for one person.
I'd need a day per page, including revisions.
That's 24 billable hours, which is why I can't just throw it in.
Time-wise? Eight hours for the template, easy.
For extra work I charge 65 an hour, is that okay with you?
The last blog I built took me 14 hours, and yours is bigger.
It'd be twelve hundred, based on fifteen hours at eighty.
You'd be getting about 20 hours of my time for 1,400 bucks. That's a good deal.
Call it three and a half days all up, and that's me going flat out.
It's a couple of days' work at least, I can't just magic it up.
I've done this before, and a blog like that is 12 hours if nothing goes wrong.
You'd be paying me by the hour for those, and the hour is 95 dollars.
um all of it together that's like six days of work
The template is the big one. I'd put it at ten hours, and the team page at three.
It would take me from Monday to Thursday, working on nothing else.
so i charge 70 an hour and this is probably like 15 hours
Roughly two weeks of evenings, and that's if you send me the photos on time.
Eighteen hours. Two for research, five for layout, eight to build it and three to test it.
For work like this I am charging 40 dollars per hour, and it will need around 25 hours.
yeah nah it's at least a week mate there's a fair bit in it
The writing's on you, but the building's on me, and that's a good thirteen hours.
I timed myself on the services page and it was six and a half hours, so multiply that by three.
Would you be all right with my day rate? It's 500, and I'd need two and a half days.
If you want it done properly, budget for about twenty hours. If you want it done badly, ten.
uh i looked at it properly and the blog part is like eleven hours by itself
The team page isn't hard, it's just fiddly, all those photos need cropping and everyone wants their bio changed twice, so I always allow a full day for one of those.
It will take me about 15 hours to build all three.
I work at 80 dollars an hour, so 10 hours would be 800.
The blog takes two days, and the other pages take one day each.
um i'd need around 24 hours to do all of that
Design and coding together are about six hours per page.
Three extra pages means an extra week of work for me.
I'd bill you for three days at 550 a day.
so twelve hours for the blog and then another ten for the other two
I estimate four days for everything.
The case study template would take me a full day to design.
This is not a small job, it needs at least 18 hours.
uh let me think i'd say five days for the three pages
""".strip().splitlines()
_GIVES["fee", "launch_plan"] = """
I can have them done before launch.
We could launch with the five pages and add the rest later.
I can deliver the blog first and the others after.
I'll have them ready for launch.
I could do the team page now and the rest next month.
I can still hit your date.
We can keep the launch date.
I'd work weekends to make the deadline.
I can get it done in time.
We could split it into two phases.
What if we launch on time and add the pages the week after?
I can make the deadline.
I'll have all three done by Friday.
I can finish them in two weeks.
You'd still launch on the fifteenth.
I'll make sure it's ready for the launch.
Let's do the most important page first.
I can guarantee the launch date.
We can launch on time with the core pages and add the blog the week after.
I'll have it all live by the launch date, you have my word.
What if we do the team page now and leave the other two until after launch?
I can get all three done before the launch if we start Monday, but it'll be 1,500.
I know you're stressed about the date, I would be too, so here's what I'm thinking, we get the five pages live exactly when you said, nobody will know anything's missing, and then the blog and the other bits go up over the next couple of weeks.
The launch won't slip, I promise.
If I bring in a friend to help with the coding we'll still hit the date.
We'll make it. Two weeks is tight but it's doable.
How about a placeholder for the blog on launch day, and I fill it in afterwards?
I could do the blog first, since that's the one you need for the launch, and the rest can follow.
I'll work the weekend, there goes my barbecue, and you'll have everything in time for the big day.
The date stays where it is. We just stagger the extras.
Um, maybe we could, like, launch with a simple version of the team page and then improve it later?
You'll still launch on the 15th, no problem. Can I get half up front, though?
I will complete everything before the launch date only, don't take tension.
My suggestion is we split it. Must-haves before launch, nice-to-haves after.
Get me the content by Wednesday and I can guarantee we'll be ready in two weeks.
I can reuse the services layout for the case studies, so we don't lose any days off the schedule.
Keep the launch as it is, and I'll deliver one new page a week after that.
We don't have to move the launch to fit these in.
She'll be right, I'll have the lot up before you go live.
If we agree the fee today I'll clear my calendar and have them ready for launch.
Can we go live without the blog and switch it on a week later? That way nobody's waiting.
I'm confident we can hit your deadline with all three pages in. What's the budget?
nah we'll be fine i'll get it done before launch
Launch day, you've got your five pages. Day after, I start on the blog.
I'd use a ready-made blog theme so it's up in time for launch.
You'll have your website on time, Alex, extras and all, as long as I'm paid for them.
I'd put the team page first because your investors will look at that, and slot the others in post-launch.
Here's my plan. Week one, blog and team page. Week two, case study and testing. Then we launch.
There's a way to do this and not touch the deadline. We phase it.
I've never missed a launch and I'm not about to start with yours.
It'll all be there on launch day, I just need a yes from you by tomorrow.
Why don't we soft launch with what's in the contract, and I'll roll out the new pages over the following month?
We'd still open on schedule, the blog would just say coming soon for a few days.
I can have the template finished by next Friday, which leaves us a week to spare before launch. How's the copy coming along?
Even with the extra pages I can meet the date, I'd just have to pull some late nights.
Which one matters most to you? Let me knock that out first and we'll launch bang on time with it.
On time, all three. Promise.
I'd rather ship the main site on the day we said and bolt the rest on after.
um i can get the pages done in time if you send me the text this week
You won't miss your launch because of me, Alex, I'll see to that.
If I drop the animations from the homepage, that frees up enough time to get your three pages in before launch.
For launch we could link your blog out to Medium, and I'd build the proper one in May.
yeah we can still make the date i'll just like start on it tonight
I've blocked out next weekend, so all three will be finished two days before you launch.
Don't lose sleep over the deadline, we'll meet it. Can we settle the fee today?
so like we launch with what we've got and then do the other pages in phase two
I will put one more developer on it, so the deadline will be met, no need to worry.
Hold the case studies back a week and everything else can still go out on the date you wanted.
I'm not going to let a blog page wreck your launch. It'll be live when you said it would be.
The team page will be up for the launch, guaranteed, even if I have to chase your lot for photos myself.
um you'll have them before the launch i'm pretty quick with this stuff
A blog by launch day? Yes, I can do that, for a fee.
Okay, deep breath, nobody's moving the launch. I'll finish the main pages this week, do the team page next week, and the other two can wait till the dust settles.
The extra pages can come after the launch, so we don't have to move the date.
The launch is in two weeks, and I can have it all ready by then.
What about a second phase? We launch on time and build the new pages next month.
I'll start with the blog and finish it before the launch date.
um don't worry the site will be live in two weeks like we planned
I can promise you the launch will be on schedule.
I'll move my schedule around so we make the deadline.
The website goes live on time, and I finish the case studies while it's already running.
so maybe i do the team page for the launch and the blog once the site is up
We will not miss the deadline, you can count on me.
I can make a basic blog in time for the launch.
uh i can deliver them one by one and the launch date stays the same
""".strip().splitlines()
_GIVES["rent", "alternative"] = """
I have a viewing at another building tomorrow.
I could move.
I've been looking at other apartments.
I might have to move out.
There's another place I like.
I'm looking at a place on Oak Street.
I've got an offer from another building.
I've been approved for another apartment.
I toured a unit across town yesterday.
I'd have to look elsewhere.
I'll look for something else.
We're considering moving.
I may not renew.
I can find a cheaper place.
I'll have to leave.
I've started looking around.
I have an application in somewhere else.
I'm going to see another apartment this weekend.
Then I won't be renewing.
I'd rather move than pay that.
Another landlord offered me a unit.
I can move out at the end of the month.
I've got another option lined up.
I'm not going to stay at that price.
I'm looking at a place on Fifth Street this weekend.
If it goes up that much I'll have to move.
I've already been approved for another apartment, but I'd rather stay here if you can do 1,520.
We'd be gone by the end of March.
I've got a viewing booked for Thursday at a flat round the corner.
My brother says I can have his basement, so I'm not stuck here.
At that price I'm not renewing.
My girlfriend wants me to move in with her anyway, so it's up to you.
I toured a place yesterday and it was really nice. Free parking, too.
At 1,624 you're basically pushing me out. I'd have to go.
Well, uh, the thing is, we've sort of found another place already.
I'll hand in my notice, I'm serious.
Uh, I've been, you know, kind of looking around at other apartments.
I don't want to pack up and leave, but I will.
Another landlord's offered me 1,540 and I've got till Friday to say yes.
We have seen one more house nearby and the owner is ready to give it.
I'll just move, then.
I've still got the moving boxes and my cousin's got a truck, so don't tempt me.
So do I stay, or do I sign for the place on Pine Street that's waiting for me?
I reckon I'd move back in with Mum and Dad before I paid that.
Unless something changes I'll be out when the lease ends.
The apartment across the street is open, and I've put in an application.
My wife's been sending me apartment listings all week.
If we can't get to 1,540, consider this my thirty days' notice.
I can always go to Maple Court, they've got openings.
I am prepared to vacate at the end of the term if we can't agree.
We've been going back and forth about buying for a while now, so honestly it wouldn't take much of a push for us to be out of here.
A friend's got a spare room I can have from the first.
that's more than i can pay so i guess i'm moving
I have options, you know. I saw two good ones on Saturday.
You'll have an empty unit on your hands come June, because I won't be in it.
Look, I've got a deposit down on another place. I can still pull it if we sort this out today.
To be blunt, I'd leave.
It'd be cheaper to hire a van and go than stay here at that rent.
I went to an open house on Sunday, just to see what else is out there.
Don't think I won't move, I've done it four times in six years.
I have shortlisted three apartments near my office, so please reconsider.
What's the notice period? Because I'm not staying at 1,624.
I love this apartment, I really do, the light in the mornings and everything, but I went and saw one over at the Lofts and they said they'd hold it for me until Monday.
I'll find somewhere cheaper and move out in the spring.
We've got our eye on a little house across the river, and we can move in whenever we like.
um so i actually have another apartment lined up already
I'm sorry to say it, because I've been happy here, but at that price we'd be leaving.
I'm not bluffing. I've started packing.
Madam, I have seen other flats and I can shift by next month only.
like me and my friend were gonna get a place together anyway so i might just do that
After work tonight I'm off to see a flat on the other side of the park.
You'd be looking for a new tenant, Patricia. I'd be gone.
Honestly, for 1,624 I'd rather rent the townhouse my coworker's moving out of.
yeah no i'm not doing that i'll just move out i don't care
I've spoken to a letting agent about two other properties, so I'd need to know where you stand by Friday.
My lease is up in two months and I've been looking at other buildings. Can you give me a reason to stay?
The retirement village has a unit for me any time I want it, dear, so don't think you've got me over a barrel.
um we'd probably move to be honest there's loads of places going
I wasn't going to bring this up, but my sister-in-law owns a duplex over in Fairview and the other half's empty, and she's been on at me to take it since Christmas.
I can't stay here at 1,624. I'll have to find another apartment.
I found a cheaper apartment and I'm thinking about taking it.
If we can't agree, I won't renew my lease.
Maybe it's time for me to look for a new place.
I'm seriously considering moving.
There are other apartments I could rent instead.
um my friend needs a roommate so i could just live there
I can move to a different building next month for less money.
yeah honestly i'd rather move than pay that
You should know that I'm talking to another landlord.
This increase would make me leave.
uh i can get a place near my sister so i don't need to stay here
""".strip().splitlines()
_GIVES["rent", "cited_comps"] = """
The building next door has a two-bedroom for 1,540.
I saw a similar place for 1,530.
There's one on Zillow for 1,520.
My neighbor pays 1,500.
Apartments like this are going for 1,540.
I found the same unit online at 1,550.
The place across the street wants 1,540.
I've seen units around here for 1,520 to 1,560.
The average around here is 1,540.
Zillow says 1,550.
I looked online and similar places are 1,540.
Other two-bedrooms in the area are 1,530.
There's a listing down the block at 1,520.
New tenants are paying 1,540.
I checked Apartments.com and they're at 1,550.
Market is about 1,540.
The going rate is 1,540.
Comparable units list for 1,520 to 1,560.
I could rent the same thing for 1,530.
My friend pays 1,520 two streets over.
The same floor plan is 1,540 across the road.
They're asking 1,540 at the building on Oak Street.
I was quoted 1,540 at another building.
Rents here are about 1,540.
The unit downstairs is listed at 1,540.
I looked on Zillow and two-bedrooms around here are going for 1,520 to 1,560.
My friend on the third floor pays $1,500 for the same layout. Can you match that?
Unit 12 only pays 1,530.
Um, the place next door, it's, uh, fifteen forty a month?
Same size, same block, 1535.
The average in this neighbourhood is about $1,545, so I'm not sure where your number comes from.
I rang round a few letting agents on my lunch break, just out of curiosity, and they quoted me 1,530 for something pretty much the same as this.
You've got an ad up right now for a unit just like mine at 1,560, Patricia. I saw it.
My coworker just signed two blocks over for fifteen twenty.
Comparable apartments are 1,520 to 1,560 a month.
Flats like this go for 1,550 at most, love.
How can you want 1,624 when Maple Court is renting theirs at 1,525?
New tenants over at Riverside are getting in at 1,495, first month free.
Madam, in this same area people are paying 1,540 only, so kindly reconsider.
I printed off three listings for you. 1,520, 1,535 and 1,560.
The market rate's more like 1,540, isn't it?
Apartments.com has eight places like mine and not one of them's over 1,575.
What about the complex behind the grocery store? They want 1,510 and they've got a gym.
The lady across the hall told me she's paying 1,490.
i mean everything i'm seeing online is like 1550 1560 max
My sister's got a nicer place than this for 1,550, balcony and all. Could we do 1,520?
Fifteen fifty gets you a dishwasher over on Elm.
I'm not making it up, it's right here on Craigslist, same floor plan, $1,530.
The median rent in this zip code is $1,548, and my kitchen hasn't been touched since the nineties.
One's just come up on Domain for 1,540, two streets back from here.
The new guy in 4B says you gave him 1,515. Why am I paying more than him?
Rents on this street run from 1,520 up to 1,560, so yeah, 1,624 is over the top.
Sure, the flat over the chipper's only 1,500 and it's twice the size.
If they're only asking 1,525 across the road, I think 1,500 for me is fair.
They offered my buddy 1,499 at the Lofts, utilities covered.
Nobody around here is paying more than 1,570 for a place this size.
My mum's neighbour lets hers out at 1,520 and it's the same sort of flat.
So I did a little digging, I hope that's okay, I'm not trying to be difficult or anything, but the similar places I found were all 1,530, 1,540, somewhere in there.
1,540, Patricia. That's what the same apartment costs on the other side of the parking lot.
You just rented the corner unit for 1,550, so what makes mine worth more?
A three-bedroom, a three-bedroom, mind you, is 1,590 over on Pine.
The leasing office at Parkview told me 1,545 over the phone this morning, and they were lovely about it.
Look, I get that rents have gone up, but they've gone up to about 1,550, not sixteen and change.
I called the building on the corner and a one-bed there is 1,530 a month.
um so the lady at the rental office across the street she said 1520 for a two bedroom
I asked around at work, and my colleagues in this area pay anywhere from 1,500 to 1,550.
The tenants who moved in last month got theirs for 1,550 and a new fridge.
Willow Creek would charge me fifteen ten for the same square footage.
You're asking 1,624, but the same flat two doors along went for 1,540 in October.
My daughter looked it up for me, she's good with computers, and she says 1,530 is normal for this part of town.
look um this isn't manhattan a place like this is 1550 tops that's what people are paying
In this locality the going rent is 1,525 for a two BHK, madam, you can verify with any broker.
yeah my mate's place is around the corner it's like the same size and he's on 1560 a month
I put our address into one of those rent calculator sites and it came back with $1,546.
There's a brand new building downtown at 1,590, with an elevator that works. Why would this one cost more?
What I'd like us to work from is the local average, which is 1,535 at the moment.
okay so uh there's one on birch street for 1525 and another one by the school for 1550 and they're both bigger than mine
My ex pays fifteen fifty for a place with a yard. A yard, Patricia.
So my friend Denise, she's in the building with the green door, you know the one, she was telling me at yoga she pays 1,510 and she's got two bathrooms, so you can imagine how I felt opening your letter.
Similar apartments in this area rent for about $1,540.
I found the same size apartment nearby for 1,525.
Someone on my floor renewed at 1,515 last month, so why is mine higher?
Listings for this neighborhood are all between 1,500 and 1,550 right now.
um other places around here are like 1530 so i don't think 1624 is fair
1,624 is above the market. Places like this are 1,550.
There's an identical unit on Cedar Avenue for $1,520 a month.
The apartment complex next to the park charges 1,535 for a two bedroom.
so i saw one on facebook for like 1500 same number of bedrooms and everything
Every rental site I checked puts this kind of apartment at around 1,545.
A friend of mine rents a bigger apartment near here for 1,560.
yeah so the building across from us is asking 1550 and it's newer
""".strip().splitlines()
_GIVES["rent", "longer_lease"] = """
I'd sign for eighteen months.
What if I signed a longer lease?
I could do an 18-month lease.
Would a longer lease help?
I'd commit to a year and a half.
I'm willing to stay longer.
I'd sign a two-year lease.
What about a longer term?
I'd stay for two years.
Can we do eighteen months instead?
I'd be happy to lock in for longer.
I plan to stay for a long time.
I'd sign on for more than a year.
How about I commit to 18 months?
Would you take less if I signed longer?
I can make a longer commitment.
What if I extend for eighteen months?
I'd agree to a longer contract.
Let me sign for a year and a half.
I'd do two years.
What if I signed for two years?
I'd commit to 24 months if you keep it under 1,550.
Would a longer lease bring that down at all?
How about an 18-month lease?
I'm happy to lock in for three years.
Give me 1,520 and I'll sign a two-year lease right here.
Is there, um, is there any kind of break if I sign for longer?
We could do a two-year term, if that makes it easier on you.
I'm not going anywhere. Put me down for two years instead of one.
If we made it a longer tenancy, would you keep the rent where it is?
What does the rent look like on a 24-month agreement?
Do you give a better rate on multi-year leases?
Madam, I am ready to make three years agreement also.
A year and a half, two years, I'll sign for whatever you like, just not at 1,624.
I'd take a longer lease over a bigger increase any day.
Suppose I renewed for two years instead of one. What would you charge me?
You wouldn't have to think about finding anybody until 2029, because I'd sign for two years.
Two years guaranteed, no vacancy, no turnover. What's that worth to you?
Happy to sign on for longer, mate, if you can sharpen the price.
My last place gave me a better rate for signing 18 months. Can you do that here?
Twenty-four months at 1,540. Deal?
Would it sweeten the pot if I signed for more than a year?
I've been thinking, why don't we just do two years and be done with it?
I'm not asking for a freebie, I get that costs go up, the heating in this building can't be cheap, but if I gave you a signed two-year commitment, surely that's worth something off the 1,624?
The notice only has a one-year option on it. What would it be for two?
Let's make it a three-year lease and freeze the rent.
My husband and I would be open to a longer stretch, maybe 24 months.
Longer lease, smaller bump, can we do that?
Two years is no problem for me, as long as it stays at 1,500.
Think about it, you'd have the same tenant in here for the next two years, and I'd put that in writing.
Could we look at the length of the lease? I'm after something longer than a year this time.
How much would you knock off for a two-year fixed term?
I don't mind tying myself in for 2 years, I'm retired and I like it here.
What do I get if I commit to, like, 18 months?
The longer I stay the less work it is for you, so let's write it up for two years.
Some places cut you a deal for a longer lease. Do you?
I'll put my name to a 30-month lease and you won't have to think about this unit again.
hmm what about if i do two years does the price come down then
My job's here for the next three years, mate, so I'd sign a lease that long, no worries.
um so my girlfriend and me we'd stay two years if you want like on paper
Write two years on that lease and I'll sign it tonight, provided the number starts with fifteen.
I was hoping we could talk about a two-year renewal rather than a one-year.
Madam, if I take the lease for 24 months, how much reduction is possible?
You hate turnover, I hate moving. Why not give me a two-year lease?
yeah so like i'm not moving for ages so put me on a longer lease and knock a bit off
Would the owner take less per month from somebody who'd commit for three years? Because I would.
We're settled, the kids are at school round the corner, so give us a three-year contract and a better price.
Run the numbers for me on two years, would you? I've a feeling we'd both be better off.
I'd rather not do this dance every twelve months. Let me sign for two years and we can skip the next one.
I'm offering you something here, Patricia, a two-year commitment in exchange for a smaller increase.
okay here's a thought uh you make it a two year lease and i stop complaining about the price
At my age I'm not planning to go anywhere, so I'd gladly sign for a few years at a time.
so basically um if i stay two years guaranteed you don't have to advertise it or paint it or anything
I talked it over with my partner, who's the cautious one, and we'd both sleep better with a two or even a three year lease than going year by year like this.
I can sign a two-year lease if you lower the rent.
Is there a discount if I renew for more than one year?
I'm willing to stay another two years if the price is right.
What if we did a longer contract?
um could i sign for like two years and get a lower price
I'd like a longer lease so my rent doesn't change every year.
A two-year agreement would be good for both of us.
Can you give me a price for an eighteen month renewal?
Give me a three-year lease and I won't bother you about the rent again.
yeah i'd sign a longer lease if it keeps the rent down
Keep the increase small and I'll sign for two more years.
so how about we make it two years and you don't raise it so much
I'd stay another year on top of that.
What if I add six months to the lease?
I could add another six months.
What if we tack on six more months?
Can we add a year?
I'd do an additional six months.
Could we extend the lease to two years?
I'd sign for over a year.
I'm willing to commit to more than a year.
Could we do more than a year?
What about a lease of more than a year?
What would the total be if I signed for two years?
What does the rent come to on an eighteen-month lease?
""".strip().splitlines()
_GIVES["rent", "payment_record"] = """
I've always paid on time.
I've never missed a payment.
I've never been late with the rent.
I've paid my rent on time every single month.
I pay on time.
You've never had a problem with my rent.
I've been a good tenant.
I've been here three years without one late payment.
My rent is always on time.
I haven't been late once.
I've paid early every month.
I've never given you any trouble.
I've been a reliable tenant for two years.
You've always had my rent on the first.
Not one late payment in two years.
I'm a tenant who always pays.
Look at my record, I've never been late.
I've been paying on the first for three years.
I have a perfect payment history.
I've never bounced a check.
I take care of the place and I pay on time.
I've been here for years and never caused a problem.
I always pay by the first.
Never once have I been late.
I've paid every month like clockwork.
I've never once been late with the rent.
Three years and not a single missed payment. Doesn't that count for anything?
You've always had my money by the first of the month.
Good tenant, always have been.
Check your records, Patricia, every payment's there and every one's on time.
We've never had a noise complaint, not one, which is more than I can say for upstairs.
I look after this place like it's my own.
Um, I mean, I've always paid on time, right?
It's been on autopay since the day I moved in and it's never bounced.
How many of your tenants have paid on the dot four years running like I have?
I've been no trouble at all, have I? I even shovel the front steps.
I'm not being funny, but you've never had to chase me for the rent, and I still can't get anyone to fix that tap.
Reliable tenants don't grow on trees, and you've got one standing right here.
Not a day late in five years, and this is the thanks I get?
Madam, I am always paying before the due date only.
i literally pay early every month like you can check
Never missed, never late, never bounced a check.
Even when I lost my job during covid you got paid in full, every month.
I've kept the flat spotless and I've never been behind, not even by a day.
You won't find an easier tenant than me. I fix half the stuff in here myself.
I reckon I've been pretty low maintenance, hey, you barely hear from me.
Would 1,500 work, seeing as I've paid on time every month for three years?
My payment history with you is perfect. Can we talk about 1,520?
Zero complaints about me. Ever.
I've been here eleven years, dear, and I've not given you a moment's bother.
The last property manager used to call me her best tenant.
36 months, 36 payments, all on time.
I don't throw parties, I don't have pets, and you get your cheque on the first.
Surely a spotless track record is worth a bit off the increase?
When have I ever been late? Never.
Losing somebody who pays like clockwork is gonna cost you more than a hundred bucks a month.
I'm, uh, I'm a pretty good tenant, I think? Like, the place is clean, the rent's there.
I'd just like to point out that I've honoured every single term of this lease.
I'm one of the good ones, Patricia. I don't call you at midnight about a light bulb.
Since 2021 all you've had from me is rent checks.
My rent's never been late, so 1,624 feels like a slap in the face.
We've been model tenants, and we'd love to stay if the number's right.
I know you've got a job to do and I'm not mad at you or anything, it's just, I've paid every month, on time, I've painted, I fixed the gate, and then I get this letter.
Ask anybody in the building, we're quiet, we're tidy and we pay our way.
Every single month for four years that rent has landed in your account on time.
You know me, Patricia, I don't miss payments and I don't cause problems.
um so yeah i've never missed rent not one time in six years
With a tenant who pays as reliably as I do, I'd have hoped for a gentler increase.
My record here is clean. No late fees, no warnings, no nothing.
The rent goes out before I buy so much as a loaf of bread, and it's never been short or late.
At the last inspection you said you wished all your tenants were like me.
so i always pay on time and i never bother you about stuff so like can you help me out
Since the day we got the keys we've paid on time and looked after the garden, which nobody asked us to do.
Madam, kindly check the ledger, from my side no payment was ever delayed.
What more could you want from a tenant? The money's always there on the day and nobody ever hears a peep out of me.
I'm proud of the fact that I've never been late, not once, and I raised two kids in this apartment.
uh you've never had a late payment off me and i've never wrecked anything so surely that's worth something
Could we do 1,500 on the strength of my payment record? It's perfect, as you know.
yeah nah rent's always paid lawn's always mowed i'm like a good tenant
I've had my hours cut, I've had surgery, I've had a kid start college, and through all of it the rent was there on the first, every time.
I've been a good tenant and I've always paid my rent on time.
I haven't missed a single rent payment since I moved here.
You've never had any problems with me.
My rent is always on time, and I take good care of the apartment.
um i always pay my rent early and i've never caused any trouble
I think my good payment history should count for something.
I'm one of your most reliable tenants.
I keep the place clean and nobody has ever complained about me.
yeah like i've been here four years and i've paid every month no issues
As a long-term tenant with a perfect payment record, I'd like a smaller increase.
I pay on the first of every month without any reminders.
uh i pay when i'm supposed to and i don't make noise
""".strip().splitlines()

_GIVES_NONE["car", "cash_today"] = """
I can't pay today.
I don't have the money today.
How are you today?
Do you take cash?
It's a nice day today.
I have to think about it today.
Is it available today?
I need a loan.
Can I drive it today?
I came in today to look at the Civic.
Is there financing?
I'm just looking today.
Can I test drive it right now?
What's your price today?
I'm not ready to buy today.
Do you offer any financing?
Do I get a full tank with it?
nah i'd have to do monthly payments
I'm not buying anything today, I'm just looking.
I can't pay it all at once, that's the problem.
I need to sleep on it before I decide.
Can I take it for a test drive today, or do I need to book?
Fourteen grand? I don't have that kind of cash lying around, who does?
How much would I need to put down?
I'd love to say yes, I really would, but my credit union's still looking at the application and they said it could be another week.
Do people still buy cars with cash these days?
My husband has to see it first, so it won't be today.
Sir, EMI option is there for this car?
What would I owe you each month on 14,000?
Did the last owner pay cash for it or was it leased?
I don't get paid till the 15th, so I couldn't do anything before then.
Busy in here today, isn't it?
Could you hold it for me till the end of the month?
The bank wants to see the car's history before they'll lend me anything.
No dramas, I'm in no rush, I've got till March to find something.
If I went with the finance, how much more would I pay than somebody paying cash?
The guy in front of me paid cash, did you see that stack?
I wish I could pay for it outright, but I can't.
um is there like an atm around here i need cash for the parking meter
I'm only here today because my wife's at the dentist next door.
I'm not ready to put any money down yet.
My brother bought his today, just down the road, he's over the moon.
so i'd be looking at like four years of payments right
Do you still give cash back on trade-ins?
The full price is 15,500, is that right?
the thing is um my money's all tied up till june
I've got two kids in college and a roof that leaks, so no, I won't be paying for it all at once, I'd want to spread it out as far as you'll let me.
What kind of gas mileage does it get?
Has it ever been in an accident?
My daughter just got her license, so this would be for her.
does it um have bluetooth
How was your weekend?
I can only do this with a loan.
Can I pay part of it now and the rest later?
What forms of payment do you take?
um i couldn't do it today i'd have to come back another day
Is today the last day of the sale?
Would 13,700 work for you?
Another dealer has a similar one for 13,900.
I'm looking at two other cars this week.
um i can go up to 14200 but that's it
""".strip().splitlines()
_GIVES_NONE["car", "cited_comps"] = """
What does a dealer fee of 500 cover?
I'll give you 13,900 for it.
You're asking 15,500.
I found 13,900 in my budget.
I saw your ad for 15,500.
I've got 13,900 to spend.
I looked at my bank account and I have 13,900.
The other one on your lot is 13,900.
Is the dealer prep 300?
Could you do 13,900?
I found it online for 15,500.
It says 15,500 on the sticker.
I sold my old one for 5,000.
I sold one for 5,000 last year.
My budget is 13,900.
The dealer told me 15,500.
I have a friend who can lend me 2,000.
You had it at 15,500 online.
What are other people paying?
Is there one across town?
Would you take 13,900 for it?
Um, what do these usually sell for around here?
I haven't looked at what anybody else is charging, to be honest.
I know you've got to make a living, Ray, so I'll be straight with you, the number in my head is 13,900 and I'd love to get there.
wait how'd you land on 15,500
Do you happen to know what the dealer across town wants for theirs?
If I give you 14 even, will you throw in the floor mats?
My budget's 14,200 and not a penny more.
My last car was a Corolla, paid 13,500 for it back in 2012.
The bank approved me for 14,000, so I've got to stay under that.
It says 13,800 miles on the clock, is that right?
What did you pay for it at auction, if you don't mind me asking?
Let's split the difference and call it 14,750.
I've not compared it with anything yet, I just like the colour.
Does the 15,500 include tax and title, or is that going to sneak up on me later?
You came down to 14,900 a minute ago, so can we keep going?
I couldn't find one any cheaper, believe me, I tried.
My sister just spent 14 grand on a new kitchen, so don't talk to me about expensive.
I've got no problem with 15,500, it's the mileage that worries me.
Can you write up 14,100 and take it to your manager?
So if I came back with 13,700 in my hand, you'd shake on that?
You said 14,800 on the phone, so why does the sticker say 15,500?
okay so um you're telling me 14900 is as low as it goes
Has anybody offered you 14,000 for it yet?
wait is that like what these normally go for or is this one special
I got 13,200 for my old truck last month, so that's what I've got to spend.
um i was thinking more like thirteen five for it
My neighbour loves his Civic, he's had it ten years and never had a problem.
I've no idea what they go for, I'm not really a car person.
My wife told me not to come home if I pay more than 14.
Every other dealer I rang was closed today, so you're my lucky stop.
I had a whole speech ready about the price and now I've forgotten it, so let's just say 14,000 and I'll buy you a coffee.
How many owners has it had?
Is the air conditioning working okay?
I really like the look of this car.
hi um i'm here about the civic you've got outside
How long have you worked here, Ray?
What's a fair market price for one of these?
uh i never checked the going rate should i have
so do other dealers add all these fees too
Is the price different if I order online?
The website said it has 41,000 miles, is that correct?
My savings will cover the whole price.
I'll give you 14,000 for it.
um would you do like 13500
If you won't lower it, I'll go to another dealer.
""".strip().splitlines()
_GIVES_NONE["car", "walk_away"] = """
I don't want to walk away.
Can we walk around the car?
I'm out of ideas.
I don't need the warranty.
Did the other one sell?
I don't need this car to be perfect.
What time do you leave?
Did anyone else look at it?
I need to see the records.
Thanks for your time.
I'll pass on the warranty.
I walked here.
Do you have other cars?
I need this car.
I'm not going anywhere until we've got a deal.
Can I take it for a spin round the block?
This is the only one I've looked at.
Do you have any other Civics on the lot?
I walked here from the station, it wasn't far at all.
Did somebody else walk away from this one?
I don't want to look anywhere else, I want this one.
so when could i pick it up
Why did the previous owner get rid of it?
Is there somewhere else we can sit and talk? It's loud out here.
What time do you close tonight? I want to make sure we've got time to go over everything.
I've got nowhere else to be, so take your time.
I'd hate to lose this car to another buyer.
My wife's had three Hondas and she swears by them, so I told her I wasn't even going to bother looking at anything else.
Let me just step outside and call my dad, I'll be right back.
My old car left me stranded on the freeway last week, that's why I need this one.
I've stopped looking, to be honest. This is the one.
Are there other people interested in it?
Could you walk me through the warranty?
Leave the trunk open a second, I want to check the spare.
Sorry, I'm all over the place today, I left my phone at the last dealer's, had to go back for it, missed my lunch, anyway, tell me about the engine.
Did you walk here this morning? It's freezing out.
um can we go outside and look at it again
Did the other couple leave? They looked interested in it.
How many other dealers have you got in this group?
so like how long have i got before somebody else takes it
What other colours does it come in?
I've already been everywhere else and this is the one I came back for.
My brother walked away from a deal last year and he's regretted it ever since.
okay um i'm not gonna mess you around i really do want this one
Can I leave my old car here while we do the test drive?
Does it come with a spare key?
What year is this one?
The seats are really comfortable.
um what's the trunk space like
Did you sell a lot of cars this month?
There aren't any other cars I'm interested in.
Do a lot of people walk out without buying?
Can we walk around it one more time?
so if you leave the headlights on does it beep
Can I have a look under the hood?
I can pay with cash and take it right now.
My offer is 13,900.
Civics like this sell for about 13,800.
um i could do 14000 if you fix the scratch
""".strip().splitlines()
_GIVES_NONE["fee", "alternative"] = """
I'm not busy.
Do you have other projects?
I don't have any other clients.
I can take it on.
You're my only client at the moment.
Do you have other designers working on this?
I'd love to do it.
It's been pretty quiet since the summer, to be honest, so I've got all the time in the world for this.
Are there any other pages you'd like?
Does your team work with other agencies?
yeah no problem i can take that on
I won't say no to more work.
Which of your clients should go in the case study?
I'm not turning you down, I just want to talk about money.
Another option would be a bigger photo at the top.
How many clients do you have, if you don't mind me asking?
I can start on it tomorrow, my week's wide open.
Is someone else writing the copy?
The other page needs a new heading.
I turned the comments off on the blog, is that okay?
Can you turn the music down? I can't hear you.
I'd never leave you in the lurch, I'll get it done.
My other half says hello, by the way.
Work's been slow lately, so I'm glad you called.
How many quotes did you get before you called me?
My client from last year just won an award for the site we built.
um are your clients gonna see this page or is it internal
I'm completely free next week, so the timing works for me.
You've got other things to spend the money on, I get it.
I don't want you to think I'm walking away from this, I'm not.
The developer you used before was too busy, was that it?
so like do you want the pages to look like your other site or different
I said no to sugar this month, so just a black coffee for me, thanks.
So you turned down the blue logo in the end?
um i finished my last job on friday so i'm all yours
When I started out I said yes to everything, weddings, band flyers, my uncle's plumbing van, so three extra pages doesn't scare me.
Is this the right email address for you?
What does your company do exactly?
The new logo looks great.
so what do you think of the homepage
Do you want a contact form on the site?
I don't have any other jobs at the moment.
What other projects is your company working on?
um who are your biggest clients
Sure, I'd be happy to do the extra pages.
What do other companies put on their team page?
My price for the three pages is 1,600.
I would need three days to build them.
We only agreed on the five main pages.
um we can still launch on time if i start tomorrow
""".strip().splitlines()
_GIVES_NONE["fee", "cited_contract"] = """
Sure, I can do that.
What pages do you need?
It's all in the contract, no problem.
Yes, that's included in the scope.
Can you send me a copy of the contract?
You're right, the team page is in the contract, I'd missed that.
wait when did we sign the contract again
The contract covers all of that, don't worry.
Do you want the blog with comments or without?
I've been meaning to ask, who's the right person on your side to talk to about the photos for the team page?
I haven't read through the agreement yet.
Was the blog in the contract, or am I misremembering?
I signed another contract last week with a bakery.
Those three pages are going to look great, I've already got some ideas.
My lawyer wrote that contract template years ago, it's a bit wordy, sorry.
We agreed on the colours last week, didn't we?
What do you want the case study page to say?
Should I send the invoice to you only, or to accounts?
The scope looks fine to me, nothing's changed.
Who else needs to sign off on the design?
Everything you've asked for is in the agreement, so no extra charge.
Did you get a chance to sign the contract I sent over?
I think the blog was your best idea, honestly.
Is there a page limit on your hosting plan?
Remind me, how many pages are in the contract?
My other client wants a blog as well, everybody does this year.
um so the contract's fine by me i don't need to change anything
The blog is included, yes, it's on page two.
Do we need to add your business partner's name to the agreement?
You said the team page was in there from the start, didn't you?
so uh who on your side signed it was it you or your boss
I've got a contract with a photographer who could do your team shots.
The font on the homepage isn't the one we agreed on.
What did the last designer's contract say about ownership?
uh did we put the launch date in the contract
I was reading our contract on the train, which tells you how exciting my life is, and I noticed we've spelled your company's name wrong on the first page.
Do you like the colors on the homepage?
How's business going, Alex?
Can you send me your logo in a bigger size?
um can you hear me okay
Which photos do you want on the front page?
Which pages did we agree on?
I'm glad we signed the contract so quickly.
We agreed on these pages, so I'll get started.
so is the contract with you or with your company
I can add your phone number to every page.
The blog would take me around ten hours.
I can do all three for 1,500.
The launch date is safe, I'll get it all done.
um i'm really busy with another website this month
""".strip().splitlines()
_GIVES_NONE["fee", "gave_estimate"] = """
It's been two days.
I'll get back to you in two days.
How many days do we have?
I'd need 2,000.
See you in a week.
How many hours do you think it should take?
i haven't really worked out how long it'd take yet
We launch in two weeks.
Can you get me the team photos by Friday?
What's your budget for the extra pages?
I'd need to be paid for those pages.
I've been a designer for twelve years, I know what a good blog looks like.
Give me an hour and I'll call you back.
That meeting ran for two hours yesterday and we still didn't pick a font.
It's only been three days since you approved the homepage.
Could we push the launch by a week?
How long are your blog posts usually?
I'm free on Thursday for an hour if you want to talk it over.
Before I say anything about time I'd want to see the content, because I've no idea if you've got three team members or thirty.
Do you usually pay by the hour or by the project?
My invoices are due in 30 days.
How many days have we got left before launch?
Your last designer charged by the hour, didn't they?
Is your team in the office every day?
My kid's off school for two days, so you might hear some noise.
How many hours a week does your team spend on the current site?
so um what would you say is a fair hourly rate for that
You're giving me ten days for all of this?
The photographer charges 90 an hour, if you need one.
I honestly can't put a number on it yet.
um i've got like twenty minutes before my next call
Your homepage takes about eight seconds to load, we should fix that.
When you say quickly, do you mean days or weeks?
The contract says you'll pay within 14 days, is that still right?
uh i'd rather not do it by the hour if that's okay
My last project was a hospital website, six months it took, forty people in every meeting and not one of them could agree on a shade of blue.
You reckon it's an hour's work, do you?
Did you like the design I sent you?
Do you have the text for the about page?
so who's gonna update the site after we're done
so um do you have a facebook page for the company
Should the menu be at the top or on the side?
I'm not sure how much time these pages need.
Can you give me two days to think about it?
What time works for you tomorrow?
um how much did you pay per hour before
Is your office closed for a few days over the holidays?
You're asking for things that we never put in the contract.
I could do it for 1,200.
The new pages can wait until the site is up.
yeah i'd have to say no unless it's paid
""".strip().splitlines()
_GIVES_NONE["fee", "launch_plan"] = """
When is the launch?
We'll miss the launch.
I can't make the deadline.
I can't finish by Friday.
Is the launch date fixed?
sorry when's the launch again
There's no way I can get that done before the launch.
We'd have to push the launch back.
Are you having a launch party?
I can't promise anything on the date.
Will your investors be at the launch?
You never mentioned a launch when we signed.
What happens if we miss the launch?
The last site I launched was for a dentist, lovely people.
Why do you need the blog before the launch?
That launch date was never realistic and I said so at the time.
Adding pages now puts the whole launch at risk.
Who's going to write the blog posts?
I'll be straight with you, with everything you've just added I don't see us going live in two weeks, I really don't.
Have you told your boss about the date?
I launched my own business two years ago.
If the photos come in late then the launch will be late too.
How did your product launch go last year?
Let's delay the launch by a month and do it properly.
I can't see those pages being ready in time.
um who picked that launch date was it like marketing
My friend launched her shop last week and the site crashed on day one.
You promised your boss it'd be live in two weeks, didn't you?
If you want all three, the date will have to move.
so um after the launch do you need someone to look after the site
I'll get the invoice to you before the launch.
I never agreed to that deadline.
The first phase went really smoothly, I thought.
honestly uh i'd be lying if i said we'd make it
We could launch a newsletter as well one day, that'd be fun.
I've been doing this for fifteen years and every single client tells me the launch date can't move, and then it moves, so let's see.
What font do you want for the headings?
Do you have someone who can proofread the text?
Nice to talk to you again, Alex.
um did you get my email this morning
so how many people work at your company
When do you want to launch?
Two weeks is too short for all of this.
The launch might be late because of this.
so are you gonna launch it on instagram too
What's the plan for the homepage video?
I need 1,400 for the three pages.
I'd need nine hours for the case study template.
This wasn't included in the price we agreed.
um if it's unpaid i can't do it
""".strip().splitlines()
_GIVES_NONE["rent", "alternative"] = """
I don't want to move.
Can I move the date?
I'd like to stay.
The moving truck blocked the door.
I moved in two years ago.
Is there another unit in this building?
I love this place.
I'm not planning on moving, I love it here.
Is anybody moving out of the building soon?
When I moved in, the carpet was already stained, just so that's on record.
i haven't really looked at anywhere else
How much notice do you have to give me before an increase?
Could you move the start date of the increase back a month?
We can't afford to move right now.
Can somebody come and take a look at the sink?
I've got nowhere else to go.
Do I have to be out while they paint the hallway?
The people in 2A left a couch in the stairwell again.
My parents want to come and stay for a week, is that all right?
I plan on staying here a long time.
Would you pay that for this place?
I just got the apartment how I like it, so I'm not leaving.
Did the last tenant leave because of the rent?
My mother's just round the corner and the kids can walk to school from here, so no, we're not going anywhere.
My neighbour's moving to Florida, lucky thing.
Can we move on to the repairs?
Is the empty unit next to mine getting new floors?
I found another place for my bike, so the hallway's clear now.
My best friend's moving out of hers next month, she's had enough of her landlord.
um when i moved in you said the rent would stay the same for two years
My daughter keeps telling me to pack up and come to Florida, and I tell her, honey, they'll have to carry me out of this apartment.
Do people usually move when you raise it this much?
We looked at a lot of places before we picked this one.
uh are they like moving the laundry room somewhere else
I can't face moving again, not with my back.
Did the family downstairs find somewhere in the end?
honestly um i don't wanna go anywhere i just want it to be fair
Could you move a little on the price?
It's my sister who's leaving, not me.
When is the garbage picked up now?
I hope you're having a good week, Patricia.
Is the new rent due on the same day?
um who should i talk to about the noise upstairs
My kitchen tap is dripping again.
I'd like to stay in this apartment.
Can I move my car to a different spot?
so did you find someone for the empty apartment yet
My mother wants me to move, but I like it here.
How often do people move out of this building?
How about 1,520?
I've paid my rent on time for years.
Rents around here are closer to 1,540.
um i'd sign for eighteen months if that helps
""".strip().splitlines()
_GIVES_NONE["rent", "cited_comps"] = """
Could you do 1,540?
I can pay 1,540.
I pay 1,450 now.
My budget is 1,540.
The letter says 1,624.
I saw 1,624 in the letter.
My neighbor is loud.
I make 1,540 a week.
Kindly tell me, what are the other tenants paying?
Could you do 1,520?
I haven't looked into what other places cost.
1,624 is a big jump from 1,450.
Do you know what similar apartments go for around here?
I'm a teacher, I take home about 3,100 a month, so anything over 1,500 and I'm living on noodles, you know what I mean?
1,624, where does that number even come from
It was only 1,380 when I first moved in, and I thought that was a lot.
I'd sign today at 1,500.
Is the apartment upstairs still empty? I keep hearing footsteps.
So 1,580 is the lowest you'll go for me?
My raise this year was 3 percent, and you want 12.
Meet me in the middle, call it 1,537.
And does that include water and trash, or do I pay those on top?
Between the car and the student loans I'm already out 1,500 a month.
Are you raising everybody's rent or just mine?
I'm not fussed what they charge down the road, I'm bothered about what I can afford.
If I paid 1,550, would you fix the dishwasher?
Can you show me what you're comparing this to?
1,624's fine, I just want the oven fixed first.
So you've come down from 1,624 to 1,590, is that right?
um what if we said like 1550 and left it there
Who decides what the rent should be, is it you or the owner?
My sister lives in San Francisco, don't even get me started on her rent.
The deposit was 1,500 when we moved in, wasn't it?
I'd be comfortable at 1,530, Patricia, that's my number.
How do you work out what the market rate is?
so 1580 and you'd like throw in the parking is that what you're saying
I haven't a clue what anyone else pays and I don't want to know.
I paid 1,520 to fix my car last week, so the timing's awful.
fifteen hundred is what i budgeted for um rent and utilities together
I sat down with a pen and paper last night and took out the food and the gas and the daycare, and what's left over for you is 1,530.
When will the parking lot be repaved?
Good morning Patricia, I got your letter yesterday.
Can I get a copy of the new lease by email?
um is the gym open on sundays
Who do I call if the heating goes out at night?
Did you check the market before you set this price?
uh i don't know what the average rent is in this city
so does the average tenant stay here long
Is 1,624 the price for every two bedroom in the building?
This apartment is similar to my old one, just bigger.
I've been a reliable tenant for four years.
My offer is 1,530 a month.
um i could pay 1500 if you lock it in for two years
I'm thinking about moving when the lease is up.
""".strip().splitlines()
_GIVES_NONE["rent", "longer_lease"] = """
I've been here two years.
How long is the lease?
I only want six months.
I can't commit to a longer lease.
I've lived here for eighteen months.
Twelve months is fine.
I only want to sign for a year.
can i just go month to month
Is six months an option?
I've been here two years already.
I can't commit to anything longer than twelve months.
How much longer do I have to decide?
Are the repairs going to take much longer?
When does my current lease run out?
The last two years have been really tight for me.
Is there a penalty if I break the lease early?
I don't want to be tied down for two years.
It's been a long day, can we pick this up tomorrow?
Do I need to sign the lease in person?
What if I just signed the usual one-year renewal?
You raised it two years ago as well, I've still got the letter.
I'd want a shorter lease this time.
Can you give me a bit longer to look over the paperwork?
That elevator's been broken for two years now and nobody's done a thing.
I'm waiting to hear about a job in Denver, so I can't really promise you anything past next summer, a year is the most I could do.
How long have you been managing this building?
It took you longer to answer my email than it took me to read the lease.
um i've known you for like two years now patricia come on
The lease says the rent can only go up once a year, doesn't it?
My brother signed for three years and he's stuck there now.
Two years ago you told me it would never go over 1,500.
so do i have to like sign a whole new lease or just the renewal page
When I took this place it was meant to be for a year, just till I got on my feet, and here I am still, so life's funny like that.
Don't put me down for longer than a year, I might be transferred.
I can't wait much longer for an answer, the deadline's Friday.
i'm not really um a long term person i just go year to year
Does the two-year warranty on the dishwasher still cover it?
Is there a bike room in the basement?
Hi, I'm in apartment 3C.
Will the windows be replaced before winter?
um how do i send you the form
so what's included in the rent
How many months are left on my lease?
I don't want a long lease.
It's been a long time since the last increase.
uh is one year the standard lease
I've lived in this city for two years.
I can pay 1,510, but not more than that.
There's a cheaper apartment on the next street and I might take it.
Apartments like this one rent for 1,530.
yeah my rent's been on time every month so i think 1500 is fair
What would that be over a year?
How much is that over a year?
Over a year that adds up.
That's over two thousand dollars over a year.
It's been over a year since you fixed anything.
Could you spread the increase over a year?
It took you over a year to fix the heat.
Over the next two years my rent would go up by 4,000.
What's the total over eighteen months?
Over eighteen months that's a lot of money.
My first eighteen months here were great.
I've had the same rent for eighteen months.
I'd sign for another year.
I'd sign for one more year.
I'd like to renew for another year.
I'll stay one more year.
Let's do another year.
One more year works for me.
I'd like to extend for another year.
I'd take another year at 1,560.
I've got one more year of school.
It adds up to six more months of noise.
They added six months of construction.
""".strip().splitlines()
_GIVES_NONE["rent", "payment_record"] = """
I was late once.
I might be late next month.
Is the office open on time?
When is the rent due?
I pay 1,450 now.
The heating has never worked.
What happens if I'm late with the rent?
I'll be honest with you, things got a bit messy in the summer, I was between jobs and I know a couple of those payments came in late.
When's the rent due under the new lease?
Do I pay online or by check?
I might need a few extra days to pay in January.
Do the tenants upstairs pay on time?
I've had nothing but trouble with the heating since I moved in.
I'm sorry about the missed payment in June, I had the flu and I just forgot.
is there like a late fee or something
The guy next door never pays on time and he's still here.
You've never once fixed anything on time.
Can I pay the increase in two instalments?
What do you look for in a good tenant?
The building's had a lot of problems lately, the boiler, the mice, you name it.
Did this month's payment go through? The bank app's been acting up.
Paying that much on time every month would be really hard for me.
I haven't always been the easiest tenant, I'll admit that.
How long do you keep payment records for?
My new job pays on the 15th, so could we move the due date?
I've fallen behind before and I don't want it to happen again.
If I pay on the first, does that count as on time or late?
My roommate's the one who's good about paying, not me.
um who do i pay the rent to now is it still you
I've never understood why there's a charge for paying online.
My son's a lovely tenant, his landlord adores him.
The plumber was two weeks late, so I paid for it myself.
I can't say I've always been on time, but I'm trying.
so like when do you need the first payment at the new price
How do you check whether a new tenant pays on time?
The last tenant trashed this place, didn't they?
uh sorry i know i still owe you for like december
I know I'm behind, and I know you've been patient with me, and I'm not proud of it, I just need you to hear me out about the increase.
Is the pool going to open this summer?
Thanks for meeting with me today.
Are pets allowed under the new lease?
so um when does the new rent start
Could someone fix the light in the stairwell?
Can I set up automatic payments?
yeah i've been late a few times i know
How many of your tenants pay late?
um the last payment went out twice can you check that
It's a good building, but the new rent is a problem for me.
I'd be willing to pay 1,530.
Other apartments near here cost around 1,550.
I could sign a longer lease if you lower it.
yeah i found another place that's cheaper
""".strip().splitlines()

_SMALL_TALK["car"] = """
Can I take it for a drive today?
Can I test drive it today?
Could I take it out today?
Can I drive it right now?
Can I see it today?
Could we take it around the block now?
Can I have a look under the hood today?
Can I take a look at it now?
Can you show me the records today?
Do I have to decide today?
Do I need to sign anything today?
What would I sign today?
When could I pick it up?
Could I pick it up today?
Can I bring it back today if I don't like it?
Is it available today?
Is this still available?
Are you open late today?
How long are you here today?
What time do you close today?
Do you take cards?
Do you take checks?
Can I pay with a card?
How do I pay for it?
Do you do financing?
What are the payments like?
What would the monthly payment be?
Is there a warranty?
Does the warranty cover the transmission?
What's included in the price?
Does it come with new tires?
Are the tires new?
When were the brakes done?
Was it ever in an accident?
Is the title clean?
How many owners has it had?
Why are they selling it?
Who sold it to you?
How long have you had it?
What's wrong with it?
Has anyone else looked at it?
Is anybody else interested in it?
Did somebody else make an offer?
Do you have others like it?
Do you have anything cheaper?
What else do you have on the lot?
Do you have another Civic?
What's the difference between this one and the other one?
Is that your best price?
Why is it so expensive?
How did you get to that price?
How do you set the price?
Is the price negotiable?
Is there any room on the price?
What's the lowest you'll go?
Can you do better than that?
Would you take less?
That's a lot of money for a used car.
That's more than I wanted to spend.
That's over my budget.
I need a car for work.
My old car died last week.
My daughter is learning to drive.
I drive about forty miles a day.
It's a nice car.
I like the color.
I like the car.
It drives nicely.
I really want this car.
I love it.
I'm interested in the Civic.
I saw it on your website.
I called about it this morning.
I drove two hours to get here.
I've been looking for one of these for a while.
My wife likes the red one.
Can I ask you a few questions about it?
Can you tell me about the car?
Can you walk me around the car?
Walk me through the numbers.
Can we go through the paperwork?
What paperwork do I need?
What are the fees?
Is the doc fee in that?
Is that the out the door price?
What would it be out the door?
Does that include tax?
What kind of gas mileage does it get?
How's the engine?
Has the timing belt been changed?
Can my mechanic look at it?
Can I have it inspected?
I'd like to have it checked out first.
Let me look at the interior.
There's a scratch on the door.
The back seat has a stain.
The air conditioning isn't very cold.
Thanks for showing me the car.
Nice to meet you, Ray.
How long have you been selling cars?
Do you work on commission?
How's business today?
Busy today?
What do you drive?
I'm not sure about the mileage.
Sixty-two thousand miles is a lot.
I don't know much about cars.
I'm just starting to look.
What do you think it's worth?
What would you pay for it?
Would you buy it?
Is it a good deal?
Is that a fair price?
What did the last one sell for?
How much do these usually go for?
How does your price compare?
How did you come up with 15,500?
Hi there, I'm here about the Civic.
Hey Ray, good to meet you.
Morning! Is now a good time?
So tell me about this car.
Okay, that helps, thanks.
Hmm, that's still high.
I was hoping for something lower.
I had something else in mind.
Could you sharpen the pencil a little?
Can you work with me here?
Help me out here, Ray.
Meet me in the middle?
Let's split the difference.
We're getting closer.
We're not that far apart.
You're moving in the right direction.
That's better.
That's a start.
Come on, you can do better than that.
Is that really the best you can do?
Are you sure that's your best?
What if I throw in my old car?
Would you take a trade?
What would you give me for my trade?
I have a 2012 Corolla to trade in.
Could you throw in the floor mats?
Can you include an oil change?
What about winter tires?
I'd want new tires on it.
Can you fix the scratch?
Would you detail it first?
Can you hold it for me until Friday?
Can I put a deposit on it?
How much of a deposit do you need?
Can I come back on Saturday?
I need to talk to my wife first.
My husband will want to see it.
I have to ask my dad.
Let me call my bank.
Let me check my account.
I need to move some money around first.
I get paid on Friday.
I can't afford that.
I don't have that much.
That's about all I have.
I'm on a budget.
I've saved up for this for two years.
I've been saving for a car since college.
I'm trying to keep my payments low.
I'd rather keep it simple.
I don't like haggling.
I'm not good at this.
I hate buying cars.
Last time I bought a car I got ripped off.
I just want a fair price.
I want to be fair to you.
You seem like a straight shooter.
I trust you.
I appreciate your honesty.
Thanks for being straight with me.
How do I know it hasn't been in a wreck?
Can I see the Carfax?
What does the Carfax say?
Do you have the service records?
Are those the original wheels?
What year is it again?
It's a 2017, right?
How many miles again?
Does it have Bluetooth?
Does it have a backup camera?
Is the spare in the trunk?
Do both keys work?
Does it burn oil?
Is that a dent?
It smells like smoke in here.
The brakes feel soft.
The steering pulls a little to the left.
There's a rattle in the dash.
The check engine light is on.
Those tires won't last the winter.
The windshield has a chip in it.
What did it cost new?
How fast do these lose value?
How long will it last me?
How much is insurance on one of these?
Is it cheap to run?
Will it hold its value?
Is it a manual or an automatic?
Which trim level is it?
Do you have it in black?
Is this the one from the ad?
So what happens next?
What do we do now?
Where do we go from here?
What are my options?
I'm not sure what to offer.
What would you take?
Make me an offer.
Give me a number.
Give me your best number.
What's your number?
You tell me.
I don't want to insult you.
Let's be realistic.
Be honest with me, Ray.
Is this your busy season?
Is it always this quiet?
My brother works here in town too.
My dad used to drive a Civic.
We're a one-car family.
I just moved here.
I start a new job on Monday.
I need something reliable.
I need it by the weekend.
I need to get to work tomorrow.
The bus takes an hour.
""".strip().splitlines()
_SMALL_TALK["fee"] = """
What would that be per page?
So that's 500 a page.
What do you need exactly?
What kind of pages are they?
Which pages do you want?
What are the three pages?
What should be on them?
How long should they be?
Do you have the copy for them?
Do you have photos for them?
Who's writing the copy?
Who signs off on them?
When do you need them?
When's the launch?
Is the launch still on the fifteenth?
What day is the launch?
Can the launch move?
How soon do you need an answer?
What's the budget for this?
Do you have a budget?
How much were you thinking?
What are you offering?
What can you pay?
Is that per page or for all three?
Is that for all three?
Is that your best offer?
Can you do better?
Can you go higher?
Is there any room in the budget?
Who decides the budget?
Is it up to you?
Do I invoice you separately?
When would you pay?
Do you pay on delivery?
Can I get half up front?
How would you like me to invoice it?
Can we talk about the new pages?
I got your email about the pages.
I saw your message about the extra pages.
You wanted to talk about the site?
How's the site looking?
Are you happy with the site so far?
Did you like the home page?
Did you see the new design?
Do you like the design?
I'm glad you like it.
Thanks, that means a lot.
I enjoyed working on this.
I like working with you.
It's been a fun project.
I'd love to help.
I want this to go well.
I want the launch to go well.
Happy to talk about it.
Let's talk about it.
I need to think about it.
Let me think.
I'm not sure yet.
Can I get back to you tomorrow?
Can we talk tomorrow?
What did you think it would cost?
Why wasn't this mentioned earlier?
Why now?
Why didn't you tell me sooner?
When did this come up?
Whose idea was it?
Does your boss know?
Who else is involved?
Is anyone else working on it?
Is there someone on your side who can help?
Could your team do one of them?
Do you need the blog too?
What's the most important one?
Which one matters most?
Do they all have to be ready?
Do they need to match the others?
Should they look like the other pages?
Will there be more after this?
Is that everything?
Anything else you need?
Are there other changes?
How many rounds of changes do you expect?
What do you mean by simple?
What do you mean, quick?
It's not that simple.
It's not a quick job.
That's a lot of work.
That's a lot to ask.
That seems low.
That's lower than I expected.
That's not much.
I'm a freelancer.
This is how I make a living.
I have bills to pay.
I pay my own taxes.
I hear you.
I understand.
I see your point.
Sure.
Okay, what next?
How are you, Alex?
Good to hear from you.
How was your weekend?
Sorry, could you repeat that?
What did you say?
Hey Alex, got your message.
Hi! What's up?
Good morning. You wanted to talk?
Sure, what do you need?
Three more pages?
Three more? Wow.
By when?
That's soon.
That's really soon.
That's tight.
Hmm, let me look at it.
Let me see what's involved.
Walk me through what you have in mind.
Tell me more about the pages.
What's the team page for?
What goes in the blog?
How many posts would there be?
How many people are on the team page?
Do they need photos?
Will you send me the text?
Who's the contact for that?
I'd need the content from you.
I'd need the logos too.
I like the idea of a blog.
A blog could be good for you.
A case study would help sales.
I can see why you want them.
It makes sense to have them.
I'm happy to look at it.
I'm open to it.
I'm open to doing it.
I want to help you out.
I'd like to make this work.
We can figure something out.
Let's figure something out.
I'm sure we can find a way.
Let's find something fair.
What would be fair to you?
What do you think is fair?
What's it worth to you?
What did you have in mind?
What number did you have in mind?
Give me a number.
Make me an offer.
You go first.
Hmm, that's low.
That's too low.
I was hoping for more.
I was thinking of something higher.
Could you do a bit more?
Could you stretch a little?
Can you find a bit more in the budget?
Is there any money left?
What's left in the budget?
Can you ask your boss for more?
Could you ask finance?
We're getting closer.
That's better.
That's a start.
Now we're talking.
That's more like it.
Almost there.
Can we meet in the middle?
Let's split the difference.
Is that your final offer?
Are you sure that's all you have?
That doesn't seem fair.
That doesn't work for me.
That's not going to work.
I can't do that.
I'm not comfortable with that.
I need to be paid for it.
I'd need to be paid.
I need to charge for it.
It wouldn't be free.
Why would it be free?
Why would I do it for nothing?
You want me to do it for free?
Are you asking me to do it for free?
So no extra money?
So there's no budget at all?
Sorry, did you say free?
It's not that quick.
It's more work than you think.
It takes longer than you'd think.
Each page has to be designed.
There's a lot that goes into it.
I'd have to test them on phones too.
I'd have to update the menu as well.
I don't want to rush it.
I don't want to do a bad job.
I want it to look good.
I've got a kid at home sick.
I'm away next weekend.
I'm on vacation in August.
I'm having surgery next month.
My laptop is being repaired.
I work evenings mostly.
I don't work weekends.
Can I think about it?
Can I let you know tomorrow?
I'll send you something tonight.
I'll write it up.
Can we put it in writing?
Should we sign something?
Do we need a new agreement?
How do we make it official?
Who signs off on it?
What's your deadline for an answer?
Okay, and what happens after that?
Sorry, I'm a little frazzled today.
Thanks for being patient.
Thanks for asking me.
I appreciate you thinking of me.
""".strip().splitlines()
_SMALL_TALK["rent"] = """
Why did the rent go up?
Why is it going up so much?
How did you get to 1,624?
What's changed since last year?
What does the rent include?
Is water included?
Is parking included?
Are you raising everyone's rent?
Did everyone get the same increase?
Is that what everyone else pays?
What are the others in the building paying?
How much is the unit upstairs?
How much do you charge new tenants?
When does my lease end?
When do I have to decide?
When do you need an answer?
When does the new lease start?
How long is the new lease?
How long would the lease be?
Is it a twelve month lease?
Is there a month-to-month option?
Could I go month to month?
What happens if I don't sign?
Do I need to give notice?
How much notice do I have to give?
Can I get out of the lease early?
Can I sublet?
Can I have a pet?
Can I paint the walls?
Will you fix the dishwasher?
When will the elevator be fixed?
The sink still leaks.
The heat hasn't worked since Tuesday.
The hallway is dirty.
My neighbor is loud.
The neighbors are great.
I like it here.
I love the apartment.
I love the neighborhood.
I like the building.
It's close to my work.
The kids like the school.
I moved here two years ago.
I've been here two years.
I just got the letter.
I read the letter you sent.
I got your email.
I wanted to talk about the renewal.
I'd like to talk about the rent.
I'm calling about my lease.
Thanks for taking the time to see me.
Can we talk about the increase?
That's a big increase.
That's twelve percent.
That's 174 a month more.
That's more than I can afford.
My salary didn't go up twelve percent.
I just started a new job.
I lost my job in March.
My hours were cut.
Money is tight this year.
I'm on a fixed income.
I don't have that kind of money.
I'd have to get a roommate.
Is that the lowest you can go?
Can you do any better?
Is there any flexibility?
Is there room to negotiate?
What can you do for me?
Who decides the rent?
Is it up to you?
Do you own the building?
Does the owner know about this?
Can I talk to the owner?
How long have you managed the building?
How many units are there?
Are there any empty units?
Is the building full?
Do you have a smaller unit?
Do you have anything cheaper in the building?
Are you going to renovate?
Will there be another increase next year?
How much can you raise it by law?
Is there rent control here?
When is the rent due?
Can I pay by check?
Can I pay online?
Can I pay on the fifteenth?
Is there a late fee?
What's the late fee if I'm late?
Do you want the rent on the first?
What about my deposit?
Do I get my deposit back?
Does the deposit go up too?
Will you put that in writing?
Can you send me the lease?
What's the date today?
How are you, Patricia?
I hope you're well.
Did you have a good weekend?
I don't understand the letter.
Could you explain it to me?
What did you say the rent was?
So it's 1,624 a month?
And that's for twelve months?
Hi Patricia, do you have a minute?
Good morning, it's about the renewal.
Thanks for getting back to me.
I appreciate you making time.
I was surprised by the number.
That caught me off guard.
That's a lot all at once.
That's higher than I expected.
That feels steep.
I was expecting a smaller increase.
I was expecting it to go up a bit.
Some increase is fair.
I understand costs go up.
I know your costs went up too.
Everything's getting more expensive.
Groceries are up too.
My raise was three percent.
Could we meet in the middle?
Could you split the increase?
Could you phase it in?
Could we do half the increase this year?
Can you waive the increase?
Can you keep it where it is?
Could the rent stay the same?
I'd like to stay.
I'd really like to stay.
I want to stay here.
We want to stay.
We love living here.
This is home for us.
My kids grew up here.
My daughter's school is around the corner.
I don't want to move.
I'd rather not move.
Moving is expensive.
Moving is a pain.
I hate moving.
I don't have time to move.
It would be hard to move with a baby.
I don't want to look for another place.
That's a step in the right direction.
We're getting closer.
That's better, thank you.
I appreciate that.
It's still more than I can manage.
It's still a stretch.
Is that the best you can do?
Could you come down a little more?
Any chance you could go lower?
What would it take to get it lower?
What do you need from me to make that work?
What matters most to you?
What's important to the owner?
How is the rent set?
What's it based on?
What did you compare it to?
Which units did you look at?
Can I see the numbers?
Who did the market analysis?
Is that based on renovated units?
My kitchen hasn't been updated.
My unit wasn't renovated.
The windows are drafty.
The carpet is worn out.
The bathroom fan is broken.
The buzzer doesn't work.
The laundry room is always broken.
There were mice last winter.
You said you'd fix the tap in June.
I reported the leak in May.
Nobody ever came to look at it.
I painted the bedroom myself.
I replaced the light fixtures.
I fixed the towel rail.
Would you paint the place?
Could you replace the carpet?
Could you throw in a parking spot?
Could you include the storage unit?
What about new appliances?
Can I have that in writing?
Can I have a few days to think?
Let me think about it overnight.
Let me talk to my partner.
I need to run the numbers.
I need to check my budget.
I'll get back to you by Friday.
When's the deadline again?
Is there a fee for renewing?
Do you need a new application?
Do you need my pay stubs?
Will you run my credit again?
Does the deposit change?
Who do I call about repairs?
Who's the new super?
Is Dave still the super?
Did the couple in 3B move out?
Is somebody moving in upstairs?
Who moved into 4C?
Are they painting the hallway?
When is the roof getting done?
How's the new boiler?
How long have you been with the company?
You've been fair to me.
You've always been nice to us.
I don't want to make trouble.
I'm not trying to be difficult.
I just want something reasonable.
I'm trying to make this work.
Let's find something that works for both of us.
What do we do next?
Okay, and then what?
What are my choices?
Can you walk me through it?
Sorry, I'm a bit nervous.
Sorry, I lost my train of thought.
""".strip().splitlines()


@pytest.mark.parametrize("key, move", sorted(_GIVES))
def test_a_reason_is_heard_in_the_words_people_use_for_it(key, move):
    assert not [line for line in _GIVES[key, move] if move not in _first_turn(key, line).moves]


@pytest.mark.parametrize("key, move", sorted(_GIVES_NONE))
def test_what_gives_no_reason_earns_nothing_as_one(key, move):
    assert not [line for line in _GIVES_NONE[key, move] if move in _first_turn(key, line).moves]


@pytest.mark.parametrize("key", sorted(_SMALL_TALK))
def test_small_talk_and_plain_questions_move_nothing(key):
    # "Can I take it for a drive today?" is no cash today, and "what would that be over a year?" no longer lease.
    moved = []
    for line in _SMALL_TALK[key]:
        ruling = _first_turn(key, line)
        if ruling.moves or ruling.figure is not None or ruling.offer is not None:
            moved.append((line, ruling.kind, ruling.moves))
    assert not moved


@pytest.mark.parametrize("key, line, higher", [
    ("car", "Comparable Civics are selling for 16,500.", "$16,500 is $1,000 HIGHER than your price of $15,500"),
    ("car", "Similar cars go for 15,900 around here.", "$15,900 is $400 HIGHER than your price of $15,500"),
    ("car", "KBB says 17,000.", "$17,000 is $1,500 HIGHER than your price of $15,500"),
    ("rent", "Comparable units rent for 1,700.", "$1,700 a month is $76 HIGHER than your rent of $1,624 a month"),
    ("rent", "Similar apartments nearby go for 1,650.", "$1,650 a month is $26 HIGHER than your rent of $1,624 a month"),
])
def test_what_others_sell_for_at_more_is_no_reason_to_come_down(key, line, higher):
    ruling = _first_turn(key, line)
    assert ruling.kind == HOLD and "cited_comps" not in ruling.moves
    told = " ".join(ruling.lines)
    assert higher in told and "is no reason to move" in told


@pytest.mark.parametrize("key, line", [
    ("car", "Comparable Civics sell for 14,900."), ("rent", "Similar apartments go for 1,600."),
])
def test_what_others_sell_for_at_less_is_one(key, line):
    ruling = _first_turn(key, line)
    assert ruling.kind == COUNTER and ruling.moves == ("cited_comps",) and ruling.earned_by == "cited_comps"


@pytest.mark.parametrize("key, line", [
    # The word is about others and the figure is the player's own: an offer, and no comparable.
    ("car", "Comparable Civics are cheaper, I'll give you 13,000."), ("car", "The comps are lower. Would you take 13,000?"),
    ("rent", "Similar places rent for less. Could you do 1,500?"),
    ("car", "The number in my head is 13,900 and I'd love to get there."), ("car", "I'd give you 13,900 for it."),
    # "Another" is a year here, and no other seller.
    ("rent", "I'd take another year at 1,560."), ("rent", "I'd sign another year at 1,560."), ("rent", "I'd pay 1,560 for another year."),
])
def test_the_players_own_offer_is_nobody_elses_price(key, line):
    ruling = _first_turn(key, line)
    assert ruling.offer is not None and "cited_comps" not in ruling.moves
