package proxy

var dcIPs = map[uint16][]string{
	1: {"149.154.175.50", "149.154.175.53", "149.154.174.100", "149.154.175.209", "149.154.167.220"},
	2: {"149.154.167.50", "149.154.167.51", "149.154.167.99", "149.154.167.220"},
	3: {"149.154.175.100", "149.154.174.100", "149.154.175.209", "149.154.167.220"},
	4: {"149.154.167.91", "149.154.167.99", "149.154.167.220"},
	5: {"91.108.56.130", "149.154.171.5", "149.154.170.100", "149.154.171.237", "149.154.170.96", "149.154.171.236", "149.154.167.220"},
}

var dcTCPIPs = map[uint16][]string{
	1: {"149.154.175.53", "149.154.175.50"},
	2: {"149.154.167.51", "149.154.167.50"},
	3: {"149.154.175.100"},
	4: {"149.154.167.91", "149.154.167.92"},
	5: {"149.154.171.5", "91.108.56.130"},
}

var dcHosts = map[hostKey][]string{
	{1, false}: {"kws1.web.telegram.org", "pluto-1.web.telegram.org", "kws1-1.web.telegram.org"},
	{1, true}:  {"pluto-1.web.telegram.org", "kws1-1.web.telegram.org", "kws1.web.telegram.org"},
	{2, false}: {"kws2.web.telegram.org", "venus-1.web.telegram.org", "kws2-1.web.telegram.org"},
	{2, true}:  {"venus-1.web.telegram.org", "kws2-1.web.telegram.org", "kws2.web.telegram.org"},
	{3, false}: {"kws3.web.telegram.org", "aurora-1.web.telegram.org", "kws3-1.web.telegram.org"},
	{3, true}:  {"aurora-1.web.telegram.org", "kws3-1.web.telegram.org", "kws3.web.telegram.org"},
	{4, false}: {"kws4.web.telegram.org", "vesta-1.web.telegram.org", "kws4-1.web.telegram.org"},
	{4, true}:  {"vesta-1.web.telegram.org", "kws4-1.web.telegram.org", "kws4.web.telegram.org"},
	{5, false}: {"kws5.web.telegram.org", "flora-1.web.telegram.org", "kws5-1.web.telegram.org"},
	{5, true}:  {"flora-1.web.telegram.org", "kws5-1.web.telegram.org", "kws5.web.telegram.org"},
}

var encodedDomains = []string{"virkgj.com", "vmmzovy.com", "mkuosckvso.com", "zaewayzmplad.com", "twdmbzcm.com", "awzwsldi.com", "clngqrflngqin.com", "tjacxbqtj.com", "bxaxtxmrw.com", "dmohrsgmohcrwb.com", "vwbmtmoi.com", "khgrre.com", "ulihssf.com", "tmhqsdqmfpmk.com", "xwuwoqbm.com", "orgcnunpj.com", "zhkuldz.com", "zypoljnslxa.com", "efabnxaowuzs.com", "zaftuzsftqdq.com"}
