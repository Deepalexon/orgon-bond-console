// SPDX-License-Identifier: MIT
pragma solidity ^0.8.18;

/**
 * @title ORC20Token — шаблон токена oRC-20 для консоли Orgon Bond («Новый выпуск»)
 * @notice Обычный токен oRC-20 (аналог ERC-20/TRC-20). Весь начальный объём при развёртывании
 *         получает адрес, который развернул контракт. Три возможности выбираются при выпуске
 *         и после развёртывания не меняются:
 *         - сжигание: любой держатель сжигает свои токены (burn) или разрешённые ему (burnFrom);
 *         - довыпуск: владелец выпускает новые токены, но общий объём не превышает cap();
 *           finishMinting() навсегда закрывает довыпуск;
 *         - пауза: владелец временно останавливает все движения токенов.
 *         Если не выбраны ни довыпуск, ни пауза, владельца у контракта нет (owner() = 0):
 *         объём фиксирован, и никто не может вмешаться в обращение токена.
 * @dev Сборка для TVM Orgon (java-tron 4.7.8): tron-solc 0.8.18, оптимизатор 200, EVM paris
 *      (без PUSH0/MCOPY). supportsInterface отвечает по ERC-165 и oRC-20 (0x36372b07).
 */
contract ORC20Token {
    bytes4 private constant IID_ERC165 = 0x01ffc9a7;
    bytes4 private constant IID_ORC20 = 0x36372b07;

    string public name;
    string public symbol;
    uint8 public immutable decimals;
    uint256 public totalSupply;
    uint256 public immutable cap;          // предел общего объёма; без довыпуска равен начальному объёму
    bool public immutable mintable;
    bool public immutable burnable;
    bool public immutable pausable;

    address public owner;
    bool public paused;
    bool public mintingFinished;

    mapping(address => uint256) public balanceOf;
    mapping(address => mapping(address => uint256)) public allowance;

    event Transfer(address indexed from, address indexed to, uint256 value);
    event Approval(address indexed owner, address indexed spender, uint256 value);
    event OwnershipTransferred(address indexed previousOwner, address indexed newOwner);
    event Paused(address account);
    event Unpaused(address account);
    event MintingFinished();

    modifier onlyOwner() {
        require(msg.sender == owner, "oRC20: caller is not the owner");
        _;
    }

    /**
     * @param initialSupply начальный объём в минимальных единицах (с учётом decimals_)
     * @param cap_ предел общего объёма при довыпуске (в минимальных единицах); без довыпуска не используется
     */
    constructor(
        string memory name_,
        string memory symbol_,
        uint8 decimals_,
        uint256 initialSupply,
        uint256 cap_,
        bool mintable_,
        bool burnable_,
        bool pausable_
    ) {
        require(bytes(name_).length > 0, "oRC20: empty name");
        require(bytes(symbol_).length > 0, "oRC20: empty symbol");
        require(decimals_ <= 18, "oRC20: decimals above 18");
        if (mintable_) {
            require(cap_ > 0 && cap_ >= initialSupply, "oRC20: cap below initial supply");
        } else {
            require(initialSupply > 0, "oRC20: zero supply");
        }
        name = name_;
        symbol = symbol_;
        decimals = decimals_;
        cap = mintable_ ? cap_ : initialSupply;
        mintable = mintable_;
        burnable = burnable_;
        pausable = pausable_;
        if (mintable_ || pausable_) {
            owner = msg.sender;
            emit OwnershipTransferred(address(0), msg.sender);
        }
        if (initialSupply > 0) _mint(msg.sender, initialSupply);
    }

    // ---------- стандарт ----------

    function supportsInterface(bytes4 interfaceId) external pure returns (bool) {
        return interfaceId == IID_ERC165 || interfaceId == IID_ORC20;
    }

    function standard() external pure returns (string memory) {
        return "oRC-20";
    }

    // ---------- oRC-20 ----------

    function transfer(address to, uint256 value) external returns (bool) {
        _transfer(msg.sender, to, value);
        return true;
    }

    function approve(address spender, uint256 value) external returns (bool) {
        _approve(msg.sender, spender, value);
        return true;
    }

    function transferFrom(address from, address to, uint256 value) external returns (bool) {
        _spendAllowance(from, msg.sender, value);
        _transfer(from, to, value);
        return true;
    }

    function increaseAllowance(address spender, uint256 added) external returns (bool) {
        _approve(msg.sender, spender, allowance[msg.sender][spender] + added);
        return true;
    }

    function decreaseAllowance(address spender, uint256 subtracted) external returns (bool) {
        uint256 cur = allowance[msg.sender][spender];
        require(cur >= subtracted, "oRC20: allowance below zero");
        unchecked { _approve(msg.sender, spender, cur - subtracted); }
        return true;
    }

    // ---------- сжигание ----------

    function burn(uint256 value) external {
        require(burnable, "oRC20: burning disabled");
        _burn(msg.sender, value);
    }

    function burnFrom(address from, uint256 value) external {
        require(burnable, "oRC20: burning disabled");
        _spendAllowance(from, msg.sender, value);
        _burn(from, value);
    }

    // ---------- довыпуск ----------

    function mint(address to, uint256 value) external onlyOwner {
        require(mintable, "oRC20: minting disabled");
        require(!mintingFinished, "oRC20: minting finished");
        require(totalSupply + value <= cap, "oRC20: cap exceeded");
        _mint(to, value);
    }

    /// @notice Навсегда закрывает довыпуск.
    function finishMinting() external onlyOwner {
        require(mintable, "oRC20: minting disabled");
        require(!mintingFinished, "oRC20: minting finished");
        mintingFinished = true;
        emit MintingFinished();
    }

    // ---------- пауза ----------

    function pause() external onlyOwner {
        require(pausable, "oRC20: pausing disabled");
        require(!paused, "oRC20: paused");
        paused = true;
        emit Paused(msg.sender);
    }

    function unpause() external onlyOwner {
        require(paused, "oRC20: not paused");
        paused = false;
        emit Unpaused(msg.sender);
    }

    // ---------- владелец ----------

    function transferOwnership(address newOwner) external onlyOwner {
        require(newOwner != address(0), "oRC20: zero address");
        emit OwnershipTransferred(owner, newOwner);
        owner = newOwner;
    }

    /// @notice Отказ от владения: довыпуск и пауза становятся недоступны навсегда.
    function renounceOwnership() external onlyOwner {
        require(!paused, "oRC20: paused");
        emit OwnershipTransferred(owner, address(0));
        owner = address(0);
    }

    // ---------- внутренние ----------

    function _transfer(address from, address to, uint256 value) private {
        require(to != address(0), "oRC20: transfer to zero address");
        require(!paused, "oRC20: paused");
        uint256 bal = balanceOf[from];
        require(bal >= value, "oRC20: insufficient balance");
        unchecked {
            balanceOf[from] = bal - value;
            balanceOf[to] += value;
        }
        emit Transfer(from, to, value);
    }

    function _mint(address to, uint256 value) private {
        require(to != address(0), "oRC20: mint to zero address");
        require(!paused, "oRC20: paused");
        totalSupply += value;
        unchecked { balanceOf[to] += value; }
        emit Transfer(address(0), to, value);
    }

    function _burn(address from, uint256 value) private {
        require(!paused, "oRC20: paused");
        uint256 bal = balanceOf[from];
        require(bal >= value, "oRC20: insufficient balance");
        unchecked {
            balanceOf[from] = bal - value;
            totalSupply -= value;
        }
        emit Transfer(from, address(0), value);
    }

    function _approve(address holder, address spender, uint256 value) private {
        require(spender != address(0), "oRC20: approve to zero address");
        allowance[holder][spender] = value;
        emit Approval(holder, spender, value);
    }

    function _spendAllowance(address holder, address spender, uint256 value) private {
        uint256 cur = allowance[holder][spender];
        if (cur != type(uint256).max) {
            require(cur >= value, "oRC20: insufficient allowance");
            unchecked { _approve(holder, spender, cur - value); }
        }
    }
}
