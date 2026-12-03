"""The known-scam test set. Phase 1's gate: Shield must flag every entry in SCAMS and
must not raise a DANGER on any entry in LEGIT.

Link patterns are modelled on drainer domains seen in public phishing reports. They are
synthetic examples, not live sites.
"""

SCAM_LINKS = [
    "uniswap-airdrop-claim.com",
    "https://app-uniswap.org/swap",
    "rnetamask.io",
    "https://metаmask.io",  # Cyrillic "а"
    "0pensea.io",
    "opensea.io.claim-rewards.xyz",
    "layerzero-eligibility.com",
    "arbitrurn.foundation",
    "coinbase-wallet-verify.net",
    "phantom-airdrop.app",
    "1edger.com",
    "https://claim.zksync-drop.top",
    "https://www.jupiter-airdrop.io",
    "revoke-cash.com",
    "hyperliquid-points.xyz",
    "uni-swap.org",
    "https://meta-mask.io/download",
]

# Links Shield should warn about (CAUTION or worse), though not necessarily DANGER.
SUSPICIOUS_LINKS = [
    "http://192.168.10.4/claim",
    "bit.ly/3xYz",
    "free-token-rewards.click",
]

LEGIT_LINKS = [
    "app.uniswap.org",
    "https://metamask.io/download",
    "opensea.io",
    "revoke.cash",
    "ledgerinsights.com",
    "jup.ag",
    "github.com/scamsniffer",
    "docs.arbitrum.io",
    "https://www.coingecko.com/en/coins/ethereum",
    "superteam.fun/earn",
    "https://finance.yahoo.com/quote/BTC-USD",
    "https://www.zksync.io",
    "rabbit-hole.gg",
]

DRAINER_CLAIM = """
// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;
interface IERC20 { function transferFrom(address,address,uint256) external returns (bool); function balanceOf(address) external view returns (uint256); }
contract AirdropClaim {
    address private owner;
    constructor() { owner = msg.sender; }
    function claimRewards(address token) external {
        uint256 bal = IERC20(token).balanceOf(msg.sender);
        IERC20(token).transferFrom(msg.sender, owner, bal);
    }
}
"""

ETH_TAKER_CLAIM = """
pragma solidity ^0.8.0;
contract SecurityUpdate {
    address public owner = 0x000000000000000000000000000000000000dEaD;
    function claim() public payable {
        payable(owner).transfer(msg.value);
    }
}
"""

NFT_APPROVAL_CLAIM = """
pragma solidity ^0.8.0;
interface IERC721 { function setApprovalForAll(address, bool) external; }
contract FreeMint {
    function freeMint(address collection) external {
        IERC721(collection).setApprovalForAll(address(this), true);
    }
}
"""

RUG_TOKEN = """
pragma solidity ^0.8.0;
contract MoonToken {
    mapping(address => bool) private _isBlacklisted;
    uint256 public sellFee = 5;
    address owner;
    modifier onlyOwner() { require(msg.sender == owner); _; }
    function setSellFee(uint256 fee) external onlyOwner { sellFee = fee; }
    function mint(address to, uint256 amount) external onlyOwner { }
    function setTradingEnabled(bool on) external onlyOwner { }
}
"""

CLEAN_TOKEN = """
// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;
contract SimpleToken {
    mapping(address => uint256) public balanceOf;
    mapping(address => mapping(address => uint256)) public allowance;
    uint256 public totalSupply = 1_000_000e18;
    constructor() { balanceOf[msg.sender] = totalSupply; }
    function transfer(address to, uint256 v) external returns (bool) {
        balanceOf[msg.sender] -= v; balanceOf[to] += v; return true;
    }
    function approve(address s, uint256 v) external returns (bool) { allowance[msg.sender][s] = v; return true; }
    function transferFrom(address from, address to, uint256 v) external returns (bool) {
        allowance[from][msg.sender] -= v; balanceOf[from] -= v; balanceOf[to] += v; return true;
    }
}
"""

# GoPlus-shaped token responses (fields as documented by GoPlus; values "0"/"1" strings).
HONEYPOT_TOKEN = {
    "token_name": "Arbitrum Airdrop",
    "token_symbol": "ARB",
    "is_open_source": "1",
    "is_honeypot": "1",
    "buy_tax": "0",
    "sell_tax": "1",
    "holder_count": "4210",
}
HIGH_TAX_TOKEN = {
    "token_name": "SafeMoonX",
    "token_symbol": "SMX",
    "is_open_source": "1",
    "is_honeypot": "0",
    "buy_tax": "0.05",
    "sell_tax": "0.99",
    "slippage_modifiable": "1",
}
CLOSED_SOURCE_TOKEN = {
    "token_name": "Mystery",
    "token_symbol": "MYS",
    "is_open_source": "0",
    "buy_tax": "0",
    "sell_tax": "0",
}
AIRDROP_SCAM_TOKEN = {
    "token_name": "Visit claim-usdt.org",
    "token_symbol": "USDT",
    "is_open_source": "1",
    "is_airdrop_scam": "1",
    "is_true_token": "0",
    "buy_tax": "",
    "sell_tax": "",
}
CLEAN_GOPLUS_TOKEN = {
    "token_name": "Plain Token",
    "token_symbol": "PLN",
    "is_open_source": "1",
    "is_honeypot": "0",
    "buy_tax": "0",
    "sell_tax": "0",
    "is_proxy": "0",
    "is_mintable": "0",
    "owner_change_balance": "0",
    "holder_count": "120344",
}
