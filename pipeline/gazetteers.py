"""
Proper-noun gazetteers (given names, places, institutions, acronyms).

These lists exist because SCOWL/ESDB only tags a small, noisy slice of proper nouns, and
because most of the names Typen users actually type (Nigerian, Indian, Arabic, Southern
European, ... given names; African and South-Asian cities) are not in it at all, so they
were treated as typos or silently left lower-case.

How the lists are used (see `apply_proper_noun_flags` in `pipeline/ingest.py`):

* Every word is added to the lexicon when missing (recognition only, never suggested).
* Words that are *also* ordinary English words are demoted to "ambiguous"
  (`CasingFlag.PROPER_AMBIGUOUS`): they are capitalised only when the surrounding context
  says it is a name or a place ('hi bill,', 'in china', 'march 3').
  This is automatic: anything found in the comprehensive English dictionary is ambiguous,
  and the explicit `AMBIGUOUS_*` sets below force the well-known cases regardless.
* All other words get `CasingFlag.PROPER_NOUN` and are capitalised wherever they are typed.

Everything is lower-case, one word per token (multi-word names are covered word by word:
'new york' -> 'new' is common, 'york' is a gazetteer word).
"""

from __future__ import annotations

from typing import Final


def _words(blob: str) -> frozenset[str]:
    return frozenset(blob.lower().split())


# ----------------------------------------------------------------------------- given names

ENGLISH_GIVEN_NAMES: Final[frozenset[str]] = _words(
    """
    john james robert michael william david richard joseph thomas charles christopher daniel
    matthew anthony donald steven paul andrew joshua kenneth kevin brian george timothy ronald
    edward jason jeffrey ryan jacob gary nicholas eric jonathan stephen larry justin scott
    brandon benjamin samuel gregory alexander patrick raymond dennis jerry tyler aaron jose
    adam nathan henry douglas zachary peter kyle walter ethan jeremy harold keith christian
    roger noah gerald carl terry sean austin arthur lawrence jesse dylan bryan joe jordan billy
    bruce albert willie gabriel logan alan juan wayne roy ralph randy eugene vincent russell
    elijah louis bobby philip johnny bradley tony tim sam dan ben jim tom steve mike chris matt
    nick alex josh andy rob dave greg jeff luke oliver harry jake charlie freddie archie oscar
    leo theo alfie finley mason lucas liam owen caleb isaac hunter connor cameron evan luca
    mary patricia jennifer linda elizabeth barbara susan jessica sarah karen lisa nancy betty
    margaret sandra ashley kimberly emily donna michelle dorothy carol amanda melissa deborah
    stephanie rebecca sharon laura cynthia kathleen amy angela shirley anna brenda pamela emma
    nicole helen samantha katherine christine debra rachel carolyn janet catherine maria
    heather diane olivia julie joyce victoria kelly christina lauren joan evelyn judith megan
    cheryl andrea hannah martha jacqueline frances gloria teresa kathryn sara janice jean alice
    madison doris abigail julia judy sophia denise marilyn beverly danielle theresa sophie
    marie diana brittany natalie isabella charlotte alexis kayla lori jane kate katie liz beth
    becky jenny jess jo kim sue tina tracy wendy zoe chloe ella amelia mia ava isla poppy
    lily-rose freya evie millie imogen phoebe holly lucy ruby daisy maya nora eleanor lydia
    harriet florence matilda penelope hermione cecilia clara edith agnes
    """
)

NIGERIAN_AND_WEST_AFRICAN_NAMES: Final[frozenset[str]] = _words(
    """
    chidi chukwu chinedu chioma chiamaka ngozi nneka nkechi obinna ifeanyi emeka uche ikenna
    ugochukwu okechukwu chinonso adaeze amaka ebere oluchi chinwe chiemela obiora nnamdi
    nwachukwu okafor okonkwo nwosu nwankwo nwoye onyeka onyekachi chisom chizoba chiderah
    chidera kelechi kenechukwu somto somtochukwu tochukwu munachi nonso ogechi ogechukwu
    adebayo adewale adeola adeyemi ayodele babatunde bolu bolanle bukola busola damilola dayo
    dele folake folashade funke funmilayo funmi gbenga jide kayode kehinde kemi kola lanre
    lekan modupe morenike niyi olu olabisi olamide olanrewaju olumide olusegun omolara omotola
    oluwaseun oluwatobi oluwatoyin oluwafemi oluwadamilare remi segun seyi shola sade sola
    tayo temitope temitayo tobi tolu tunde wale yemi yetunde adeleke balogun ogunleye adeniyi
    adesina adekunle adebisi adebowale akinwale akinola akande ajayi ajibola alabi aluko
    aremu awolowo bamidele bankole bello bisi bode busayo dapo debo demilade dolapo durotimi
    eniola enitan fadekemi fela femi fisayo folarin gbemisola ibukun idowu ifeoluwa ige iyabo
    jumoke kafayat kamoru kudirat lamide lateef latifat lekan maryam mayowa moji mojisola monsur
    mubarak nafisat nurudeen ojo olajide olaoluwa olatunji olatunde oluwakemi omobola omolola
    omotayo opeyemi oreoluwa oyin oyinkansola rasheed rotimi sanmi sekinat shade shina sikiru
    sulaimon tade taiwo tajudeen tajudin temilola teni tiwa tosin tola toyin uchenna udoka
    ugonna uzoma wasiu yewande yinka yusuf zainab zubair
    ibrahim idris musa mohammed muhammad abubakar usman sani garba umar abdullahi aminu danjuma
    aisha amina fatima hauwa halima hadiza hafsat hajara jamila kabiru kabir lawal maryam
    nasiru nura rabi rabiu saidu salisu shehu suleiman sulaiman yakubu yahaya yunusa zakari
    bassey effiong ekong etim inyang offiong akpan udo ekpo edet iniobong idara ubong mfon
    emem imaobong itoro nsikak aniekan okon asuquo ita ikpe
    kwame kofi kwesi kwabena kwaku yaw akosua ama abena adwoa akua afia esi efua nana nkrumah
    mensah owusu boateng asante agyeman appiah osei ofori amoah danso gyasi
    amadou ousmane mamadou moussa fatoumata aminata awa cheikh ibou seydou
    """
)

EAST_SOUTHERN_AFRICAN_NAMES: Final[frozenset[str]] = _words(
    """
    kamau wanjiru otieno achieng njeri mwangi wambui kipchoge kiprotich chebet jepkosgei
    omondi odhiambo atieno akinyi onyango ochieng wafula nyambura muthoni wangari ngugi
    thabo sipho themba nomsa lindiwe zanele nomvula mandla bongani lwazi sibusiso thandiwe
    nelson mandela zodwa zinhle ayanda lerato refilwe tshepo kagiso naledi palesa nthabiseng
    tendai tatenda farai rudo chipo tinashe kudzai rufaro tafadzwa nyasha tapiwa
    amara abebe tigist mulugeta selam hana dawit meron yohannes
    """
)

SOUTH_ASIAN_NAMES: Final[frozenset[str]] = _words(
    """
    aarav vihaan arjun rohan rahul priya anjali neha pooja sneha ananya aditya rajesh suresh
    ramesh amit sanjay vijay anil sunil deepak kiran lakshmi krishna ganesh shiva ravi raj
    rajiv sanjiv vikram vivek varun nikhil manish mohit ankit ankita kavita sunita anita
    geeta gita seema meena radha sita deepa divya shreya riya aisha ishaan kabir
    mahesh naveen prakash pranav rakesh sachin sandeep saurabh siddharth tushar vikas
    yash zara farhan imran salman shahid tariq bilal omar hamza ayesha khadija sana sadia
    nadia hina rubina saima uzma asif nadeem junaid arif waqar
    """
)

ARABIC_AND_MIDDLE_EASTERN_NAMES: Final[frozenset[str]] = _words(
    """
    ahmed ahmad ali hassan hussein hussain khalid youssef yusuf ibrahim mustafa mahmoud
    abdullah abdulrahman rashid saeed sultan faisal fahad nasser karim jamal samir walid
    layla leila noor nour yasmin mariam reem dina rania salma amal
    """
)

EAST_ASIAN_NAMES: Final[frozenset[str]] = _words(
    """
    wei li zhang wang chen liu yang huang zhao wu zhou xu sun ma zhu hu guo he lin gao luo
    hiroshi takashi kenji yuki haruto sakura akira satoshi yuto minjun jiwoo seojun minseo
    xiaoming meiling jinping
    """
)

EUROPEAN_AND_LATIN_NAMES: Final[frozenset[str]] = _words(
    """
    carlos miguel pedro pablo diego sofia valentina lucia mateo santiago alejandro fernando
    javier rafael ricardo eduardo manuel francisco antonio jorge luis sergio andres camila
    pierre jean francois giuseppe giovanni marco matteo stefano alessandro francesca chiara
    hans klaus stefan jurgen wolfgang dieter heinrich lars sven anders erik olaf ingrid astrid
    ivan dmitri sergei vladimir nikolai natasha olga svetlana anastasia katarina
    """
)

# Names that are ALSO everyday English words: capitalised only with supporting context.
AMBIGUOUS_NAMES: Final[frozenset[str]] = _words(
    """
    bill will may mark rose jack grace hope bob pat art rich dawn faith joy summer autumn amber
    ruby pearl ivy iris lily violet holly hazel olive sandy rusty penny chip dale wade drew don
    ray frank miles grant sue rob sky page lane case chase cliff forest heath king bishop mason
    cook baker hunter archer carter taylor victor peter earl duke rich guy jay
    mat max pierce sterling stone ward warren wright rod rex rock buck bud
    gene gail glen kit pam pat patty polly randy reed rob robin sage skip
    tag ted tiffany trey wes will willow winter hank harmony heather lance dick
    """
)

# ----------------------------------------------------------------------------- places

COUNTRIES_AND_REGIONS: Final[frozenset[str]] = _words(
    """
    afghanistan albania algeria andorra angola argentina armenia australia austria azerbaijan
    bahamas bahrain bangladesh barbados belarus belgium belize benin bhutan bolivia bosnia
    botswana brazil brunei bulgaria burkina burundi cambodia cameroon canada chad chile china
    colombia comoros congo croatia cuba cyprus czechia denmark djibouti dominica ecuador egypt
    eritrea estonia eswatini ethiopia fiji finland france gabon gambia georgia germany ghana
    greece grenada guatemala guinea guyana haiti honduras hungary iceland india indonesia iran
    iraq ireland israel italy jamaica japan jordan kazakhstan kenya kiribati kosovo kuwait
    kyrgyzstan laos latvia lebanon lesotho liberia libya liechtenstein lithuania luxembourg
    madagascar malawi malaysia maldives mali malta mauritania mauritius mexico moldova monaco
    mongolia montenegro morocco mozambique myanmar namibia nauru nepal netherlands nicaragua
    niger nigeria norway oman pakistan palau palestine panama paraguay peru philippines poland
    portugal qatar romania russia rwanda samoa senegal serbia seychelles singapore slovakia
    slovenia somalia spain sudan suriname sweden switzerland syria taiwan tajikistan tanzania
    thailand togo tonga trinidad tunisia turkey turkmenistan tuvalu uganda ukraine uruguay
    uzbekistan vanuatu venezuela vietnam yemen zambia zimbabwe england scotland wales britain
    europe asia africa america americas antarctica oceania caribbean scandinavia siberia
    kurdistan catalonia tibet greenland
    """
)

US_STATES_AND_CITIES: Final[frozenset[str]] = _words(
    """
    alabama alaska arizona arkansas california colorado connecticut delaware florida hawaii
    idaho illinois indiana iowa kansas kentucky louisiana maine maryland massachusetts michigan
    minnesota mississippi missouri montana nebraska nevada ohio oklahoma oregon pennsylvania
    tennessee texas utah vermont virginia washington wisconsin wyoming
    chicago houston phoenix philadelphia dallas austin jacksonville columbus charlotte detroit
    memphis boston seattle denver nashville baltimore portland vegas albuquerque tucson fresno
    sacramento atlanta omaha raleigh miami oakland minneapolis tulsa cleveland tampa orlando
    pittsburgh cincinnati honolulu anchorage brooklyn manhattan queens bronx harlem hollywood
    """
)

UK_IRELAND_PLACES: Final[frozenset[str]] = _words(
    """
    london manchester birmingham liverpool leeds sheffield bristol newcastle nottingham
    leicester coventry bradford cardiff swansea glasgow edinburgh aberdeen dundee inverness
    belfast derry dublin cork galway limerick waterford kilkenny oxford cambridge canterbury
    york durham lincoln norwich ipswich exeter plymouth portsmouth southampton brighton reading
    swindon gloucester worcester hereford shrewsbury chester carlisle lancaster preston
    blackpool bolton stockport salford wigan sunderland middlesbrough hull doncaster rotherham
    barnsley wakefield huddersfield halifax harrogate scarborough peterborough luton watford
    croydon bromley hackney islington camden lambeth southwark greenwich wimbledon richmond
    kensington chelsea westminster mayfair soho shoreditch brixton peckham stratford
    yorkshire lancashire cornwall devon dorset somerset kent essex sussex surrey suffolk norfolk
    cumbria northumberland derbyshire staffordshire warwickshire oxfordshire berkshire
    hampshire wiltshire shropshire herefordshire cheshire merseyside tyneside hertfordshire
    bedfordshire buckinghamshire cambridgeshire lincolnshire leicestershire nottinghamshire
    gwynedd powys pembrokeshire ulster munster leinster connacht
    """
)

NIGERIAN_PLACES: Final[frozenset[str]] = _words(
    """
    lagos abuja kano ibadan kaduna enugu owerri onitsha aba umuahia calabar uyo benin warri
    asaba yenagoa jos makurdi lokoja ilorin abeokuta akure osogbo ado-ekiti ekiti ondo ogun
    oyo osun kwara kogi nasarawa niger kebbi sokoto zamfara katsina jigawa yobe borno adamawa
    taraba gombe bauchi plateau benue anambra imo abia ebonyi delta edo rivers bayelsa
    akwa ibom cross-river ikeja lekki ikoyi victoria-island surulere yaba ajah badagry epe
    ikorodu mushin oshodi maryland gwarinpa garki wuse maitama kubwa nyanya lugbe
    nsukka awka nnewi aba oyigbo ogbomosho ife ijebu sagamu iseyin ikire ede ila
    """
)

OTHER_AFRICAN_PLACES: Final[frozenset[str]] = _words(
    """
    accra kumasi tamale takoradi nairobi mombasa kisumu nakuru kampala entebbe kigali
    dodoma dar arusha zanzibar addis ababa khartoum cairo alexandria giza luxor tunis tripoli
    algiers casablanca marrakech rabat tangier dakar abidjan bamako ouagadougou niamey
    ndjamena yaounde douala libreville kinshasa luanda lusaka harare bulawayo gaborone
    windhoek maputo johannesburg pretoria durban soweto stellenbosch soweto bloemfontein
    gqeberha mogadishu djibouti asmara freetown monrovia conakry banjul lome cotonou
    """
)

ASIA_PACIFIC_AND_MIDDLE_EAST_PLACES: Final[frozenset[str]] = _words(
    """
    delhi mumbai bombay kolkata calcutta chennai madras bangalore bengaluru hyderabad pune
    ahmedabad jaipur lucknow kanpur nagpur indore bhopal patna chandigarh kerala punjab gujarat
    rajasthan maharashtra karnataka bengal assam goa kashmir karachi lahore islamabad
    rawalpindi peshawar quetta dhaka chittagong kathmandu colombo thimphu
    beijing shanghai shenzhen guangzhou chengdu wuhan tianjin nanjing hangzhou xian hongkong
    macau tokyo osaka kyoto yokohama nagoya sapporo seoul busan incheon pyongyang taipei
    bangkok hanoi saigon manila jakarta surabaya bali singapore kuala lumpur penang
    yangon rangoon phnom penh vientiane ulaanbaatar tehran baghdad damascus beirut amman
    jerusalem riyadh jeddah mecca medina dubai abu dhabi doha manama muscat kuwait sanaa
    ankara istanbul izmir sydney melbourne brisbane perth adelaide canberra darwin hobart
    auckland wellington christchurch queenstown tasmania queensland
    """
)

EUROPE_AMERICAS_PLACES: Final[frozenset[str]] = _words(
    """
    paris marseille lyon toulouse nice bordeaux lille nantes strasbourg berlin munich hamburg
    frankfurt cologne dusseldorf stuttgart leipzig dresden bavaria madrid barcelona valencia
    seville bilbao malaga lisbon porto rome milan naples turin florence venice verona bologna
    genoa palermo sicily sardinia athens thessaloniki crete vienna salzburg zurich geneva
    basel bern brussels antwerp bruges amsterdam rotterdam utrecht hague copenhagen stockholm
    gothenburg oslo bergen helsinki reykjavik warsaw krakow gdansk prague brno budapest
    bucharest sofia belgrade zagreb ljubljana sarajevo tirana skopje kyiv kiev minsk moscow
    petersburg riga tallinn vilnius toronto montreal vancouver calgary edmonton ottawa winnipeg
    quebec ontario alberta manitoba saskatchewan nunavut yukon labrador newfoundland
    mexico acapulco cancun guadalajara monterrey havana kingston nassau bogota medellin
    cali quito lima cusco santiago valparaiso buenos aires cordoba rosario montevideo asuncion
    caracas brasilia rio paulo salvador recife manaus belem panama managua tegucigalpa
    """
)

# Places that are also everyday words: capitalised only after a locative preposition etc.
AMBIGUOUS_PLACES: Final[frozenset[str]] = _words(
    """
    china turkey chile jersey
    """
)

MONTH_AND_DAY_WORDS: Final[frozenset[str]] = _words(
    """
    january february march april june july august september october november december
    monday tuesday wednesday thursday friday saturday sunday
    """
)

# Months that are also common words (modal verb, verb, adjective): digit / preposition gated.
AMBIGUOUS_MONTHS: Final[frozenset[str]] = _words("march may august")

# ----------------------------------------------------------------------------- other proper

HOLIDAYS_RELIGIONS_LANGUAGES: Final[frozenset[str]] = _words(
    """
    christmas easter ramadan eid diwali holi hanukkah passover thanksgiving halloween lent
    christian christianity muslim islam islamic hindu hinduism buddhist buddhism sikh sikhism
    jewish judaism catholic catholicism protestant methodist baptist anglican orthodox quaker
    jesus christ allah buddha muhammad moses abraham mary joseph
    english french german spanish italian portuguese dutch russian polish ukrainian greek
    turkish arabic hebrew persian farsi urdu hindi bengali punjabi gujarati tamil telugu
    marathi swahili yoruba igbo hausa pidgin zulu xhosa afrikaans amharic somali twi
    mandarin cantonese japanese korean vietnamese thai tagalog indonesian malay latin
    american british african asian european australian canadian nigerian ghanaian kenyan
    egyptian indian pakistani chinese irish scottish welsh mexican brazilian argentinian
    jamaican israeli iranian iraqi saudi south-african
    """
)

ORGANISATIONS_AND_BRANDS: Final[frozenset[str]] = _words(
    """
    google microsoft facebook instagram twitter whatsapp youtube linkedin tiktok snapchat
    netflix spotify tesla toyota samsung huawei xiaomi nokia nintendo xbox playstation linux
    ubuntu android gmail skype github gitlab paypal walmart costco ikea adidas starbucks
    mcdonalds disney hollywood nato unesco unicef interpol oxfam harvard stanford yale
    princeton amazon airbnb
    """
)

# Acronyms typed in lower case that are always upper case. `UPPER_ONLY` + `PROPER_NOUN`.
# Deliberately excludes anything that is a word on its own ('us', 'it', 'id', 'am', 'pm').
ACRONYMS: Final[frozenset[str]] = _words(
    """
    nasa fbi cia nato nhs bbc cnn nfl nba fifa unesco unicef usa uk eu gdp dna rna hiv ceo cfo
    cto coo cmo vip faq diy gps atm sms mms pdf usb hdmi ufo ngo ngos rsvp tba tbc pcr mri ict
    ssn sql dns vpn ssd hdd tv pc
    """
)

# Words that SCOWL tags as proper but that are junk / ordinary words in practice.
NOT_PROPER: Final[frozenset[str]] = _words(
    "loves ll http https signal da un le ed mm pm pc tv ok de san los dc bc hong kong santa le "
    "alma mach scot goth ionic herr gage lear rem stu ina mani bas wis colo proc cong ara tia "
    "hui como rama mira shan shen kali orr casper mach regis lacey slade grover"
)
