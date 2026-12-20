// Independent checker for the addition-only binary DRAT subset used by
// matching certificates. Accept only blocked clauses or RUP, ending in
// a RUP empty clause. No solver headers, deletion handling or general RAT.
#include <algorithm>
#include <cstdint>
#include <fstream>
#include <iostream>
#include <sstream>
#include <stdexcept>
#include <string>
#include <vector>

using Lit = uint32_t;  // 2*variable + sign
using Clause = std::vector<Lit>;

static void require(bool ok) {
    if (!ok) throw std::runtime_error("invalid input or unsupported proof");
}

class Checker {
    std::vector<Lit> db, trail, units;
    std::vector<std::vector<uint32_t>> occurrences;
    std::vector<unsigned char> is_false;
    bool contradiction = false;

    bool assume_false(Lit l) {
        if (is_false[l ^ 1]) return false;
        if (!is_false[l]) {
            is_false[l] = 1;
            trail.push_back(l);
        }
        return true;
    }

    bool rup(const Clause &clause) {
        if (contradiction) return true;
        for (Lit l : trail) is_false[l] = 0;
        trail.clear();
        for (Lit l : clause) if (!assume_false(l)) return true;
        for (Lit l : units) if (!assume_false(l ^ 1)) return true;
        for (size_t i = 0; i < trail.size(); ++i) {
            const auto &affected = occurrences[trail[i]];
            for (auto it = affected.rbegin(); it != affected.rend(); ++it) {
                Lit open = 0;
                bool skip = false;
                for (size_t j = *it; db[j]; ++j) {
                    Lit l = db[j];
                    if (is_false[l]) continue;
                    if (is_false[l ^ 1] || open) { skip = true; break; }
                    open = l;
                }
                if (!skip && (!open || !assume_false(open ^ 1))) return true;
            }
        }
        return false;
    }

    // Every resolvent on the first literal needs a complementary
    // non-pivot pair. A fresh pivot has no resolvents.
    bool blocked(const Clause &clause) const {
        Lit pivot = clause.front();
        for (uint32_t offset : occurrences[pivot ^ 1]) {
            bool tautology = false;
            for (size_t j = offset; db[j] && !tautology; ++j) {
                if (db[j] == (pivot ^ 1)) continue;
                for (Lit l : clause)
                    if (l != pivot && l == (db[j] ^ 1)) { tautology = true; break; }
            }
            if (!tautology) return false;
        }
        return true;
    }

    void add(const Clause &clause, bool check) {
        for (Lit l : clause) {
            require(l >= 2 && l < (1u << 24));
            if ((l | 1u) >= occurrences.size()) {
                occurrences.resize((l | 1u) + 1);
                is_false.resize(occurrences.size());
            }
        }
        if (check) require((!clause.empty() && blocked(clause)) || rup(clause));
        require(db.size() + clause.size() < UINT32_MAX);
        for (Lit l : clause) occurrences[l].push_back(static_cast<uint32_t>(db.size()));
        db.insert(db.end(), clause.begin(), clause.end());
        db.push_back(0);
        if (clause.empty()) contradiction = true;
        if (clause.size() == 1) units.push_back(clause[0]);
    }

public:
    void parse(std::istream &input) {
        std::string line, tag, word;
        int64_t variables = -1, left = -1;
        Clause clause;
        while (std::getline(input, line)) {
            std::istringstream fields(line);
            fields >> std::ws;
            if (fields.eof() || fields.peek() == 'c') continue;
            if (variables < 0) {
                require(bool(fields >> tag >> word >> variables >> left));
                require(tag == "p" && word == "cnf" && variables >= 0 && left >= 0);
            } else {
                while (fields >> std::ws && !fields.eof()) {
                    int64_t x;
                    require(bool(fields >> x) && -variables <= x && x <= variables);
                    if (!x) {
                        require(left-- > 0);
                        add(clause, false);
                        clause.clear();
                    } else {
                        require(x > -(1 << 23) && x < (1 << 23));
                        clause.push_back(static_cast<Lit>(x < 0 ? 1-2*x : 2*x));
                    }
                }
            }
            fields >> std::ws;
            require(fields.eof());
        }
        require(input.eof() && !input.bad() && !left && clause.empty());
    }

    void verify(std::istream &proof) {
        Clause clause;
        for (;;) {
            require(proof.get() == 'a');
            clause.clear();
            while (proof.peek() != 0) {
                Lit l = 0;
                for (unsigned shift = 0; ; shift += 7) {
                    int byte = proof.get();
                    require(byte >= 0 && shift <= 21);
                    l |= Lit(byte & 127) << shift;
                    if (byte < 128) break;
                }
                clause.push_back(l);
            }
            require(proof.get() == 0);
            add(clause, true);
            if (clause.empty()) break;
        }
        require(proof.peek() == EOF && !proof.bad());
    }
};

int main(int argc, char **argv) {
    try {
        require(argc == 3);
        std::ifstream cnf(argv[1]), proof(argv[2], std::ios::binary);
        Checker checker;
        checker.parse(cnf);
        checker.verify(proof);
        std::cout << "s VERIFIED\n";
        return 0;
    } catch (const std::exception &e) {
        std::cerr << e.what() << '\n';
        return 2;
    }
}
