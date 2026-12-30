## Purpose

The Cryptography Standard defines approved cryptographic algorithms, settings, and cryptographic modules for the purposes of encrypting data at rest or in transit within the various systems and subsystems used by the GitLab product.

The Cryptography Standard allows for a more consistent approach to cryptographic usage within GitLab, easier adaptation to industry standards and compliance frameworks (such as FedRAMP), and an overall more secure product and working environment. In addition, most of the standards are based off of recommendations from NIST (National Institute of Standards and Technology) as many of the compliance frameworks are based off of NIST standards, and NIST consistently makes solid recommendations that are adopted by many organizations globally.

## Scope

The Cryptography Standard applies to all GitLab team members, contractors, consultants, vendors and other service providers that handle, manage, store or transmit GitLab data.

This is required for coding best practices as well as client and server configurations involving cryptography for the GitLab product itself. Currently, there are numerous efforts internally by numerous Engineering teams ensuring these standards are met and maintained. The scope includes third party modules and software settings where cryptographic settings are required. Basically if it touches GitLab or GitLab customer data, the standard applies.

## Roles & Responsibilities

| Role  | Responsibility |
|-----------|-----------|
| GitLab Team Members | Responsible for adhering to the requirements outlined in this standard |
| Security Management and Cryptographic Officer (Code Owners) | Responsible for approving significant changes and exceptions to this standard |

### GitLab Responsibilities

- GitLab team members, contractors, consultants, vendors and other service providers are required to review and understand this cryptographic standard, and how to handle encryption needs for data at rest and in transit as defined below unless otherwise noted.

### Customer Responsibilities

- GitLab customers are responsible for managing their own data, should consider these standards as highly recommended, and adopt them according to their own internal requirements. GitLab handles Customer Data internally according to our non-disclosure obligations written in our Mutual Non Disclosure Agreement, and we use the controls identified in this standard.

## Standard

### Compliance and Certification Standards

While we consider these standards to be a security baseline to improve the overall security of the GitLab product, for compliance and certification efforts we will be using the following general guidelines.

- No non-public cryptographic modules. All cryptographic modules should be open source and well maintained. This is to ensure compliance with the Bureau of Industry (BIS) and Security's Export Administration Regulations regarding encryption.
- All product development shall include support for GitLab's FIPS releases, following the patterns specified in the FIPS development documentation on the roadmap. New features that are not leveraging underlying FIPS-validated cryptographic modules cannot be made available to customers who use our FIPS releases or Dedicated for Government offering. They should be disabled by default behind a feature flag or, if not possible, an option to disable the feature entirely.
- All cryptographic choices (algorithms, etc) will adhere to FIPS 140-3 minimum standards (which superseded FIPS 140-2 on 03/22/2019), and keep in mind NIST SP 800-53 as well.
- Asymmetric cryptography must use post-quantum algorithms as set out in the Algorithmic Standards. For more information, see the Post-Quantum Cryptography section.

Meeting these standards will help meet objectives such as FedRAMP compliance, but as standards such as FIPS and SP 800-53 are considered de facto global standards, it will help with compliance needs in multiple countries and industries.

### Cryptographic Modules

For regulatory requirements (such as FIPS), all cryptographic modules must be publicly available (open source) to ensure compliance with the Bureau of Industry and Security's Export Administration Regulations regarding encryption. As this compliance meets international standards per the Wassenaar Arrangement this should meet any requirements that might be encountered globally, should the situation arise.

The choice of cryptographic modules is important. It is possible that GitLab features that have cryptographic elements could find themselves having to meet stringent module requirements (FedRAMP standards, running in FIPS mode, etc) so adherence to specific modules is highly recommended. This includes the following:

- OpenSSL Cryptographic Module
- Linux Kernel Crypto API Cryptographic Module
- Libgcrypt Cryptographic Module
- Go Cryptographic Module

For the gitlab-fips package, all FIPS-validated cryptographic modules are documented on the "FIPS Compliance" Docs page, currently located here. This documentation must be kept up to date to maintain GitLab's FedRAMP and FIPS 140-2 compliance posture.

Note to developers and contributors, regardless of FIPS/FedRAMP compliance or not, coding should use the cryptographic modules mentioned above. Development with a non-FIPS version of the same module (e.g. `openssl-x.y.x` vs `openssl-x.y.z-fips`) is fine. The important point is to not introduce new code that is dependent on cryptographic modules that do not have a FIPS version or have written their own cryptographic implementations of algorithms. A list of FIPS-certified cryptographic modules can be found here.

Periodic changes to this standard can and will occur as cryptographic module upgrades and availability happen, updates or changes to cryptography in general occur, and new supported Linux server images that GitLab supports become available.

### Algorithmic Standards

The Key Exchange, Digital Signatures, and SSH requirements below apply to new work: a system or service that enters production after this version of the standard is published, or a change to the cryptographic algorithms an existing system or service uses. Adding capacity to an existing service is not new work. Existing uses that do not meet these requirements are deprecated.

GitLab services that accept connections from clients GitLab does not control MUST offer the approved post-quantum algorithms ahead of any others, and MAY accept other algorithms from those clients. Algorithms accepted from those clients MUST be at least RSA 2048, ECDSA P-256, or Ed25519.

- TLS - TLS TLS 1.3 MUST be used. TLS 1.2 is allowed only where TLS 1.3 is unavailable and a component that cannot yet be updated requires it. TLS 1.0 and 1.1 are not allowed, despite being FIPS 140-2 compliant. FIPS 140-3 and SP 800-53 standards disallow TLS 1.0 and 1.1 explicitly, as does FedRAMP which follows those same guidelines.
  - Here are the algorithms that should be used:
    - ECDHE-ECDSA-AES256-GCM-SHA384
    - ECDHE-RSA-AES256-GCM-SHA384
    - TLS_AES_256_GCM_SHA384
  - In regards to coding practices, refer to the secure coding guidelines, in particular for language-specific guidelines as well as limitations.
- Key Exchange - Key exchange MUST use ML-KEM, alone or in a standardized hybrid with elliptic-curve Diffie-Hellman. ML-KEM-768 is the minimum parameter set. Environments that must meet CNSA 2.0 MUST use ML-KEM-1024.
  - For TLS 1.3, the approved hybrid groups are those defined in RFC 10024: X25519MLKEM768, SecP256r1MLKEM768, and SecP384r1MLKEM1024.
  - Where no post-quantum key exchange exists for a use case, ECDH with P-384 or P-521, or finite-field Diffie-Hellman with a modulus of at least 3072 bits, MAY be used.
  - The classical component of a hybrid key exchange is not restricted by the minimums above.
  - ML-KEM can only be used in a FIPS environment if it is using a FIPS-certified cryptographic module. For more information see this section.
- Block Ciphers - AES. AES-256 MUST be used for all new work. GCM is the required mode (e.g. `aes-256-gcm`).
  - When using GCM mode with random IVs, a single key MUST only be invoked for encryption operations for a maximum of 2^32 times. Be aware that you may need to account for this limitation, do not assume that a framework does this already. Techniques such as envelope encryption (multiple keys) or deterministic, guaranteed unique IVs (such as a counter) may be employed, if necessary, to overcome this limitation. See section 8 of NIST SP 800-38D for further details.
  - Per SP 800-131A Rev.3 AES-ECB mode is not to be used at all. Use AEAD modes such as AES‑GCM (or AES‑CCM / AES‑KW / AES‑KWP where appropriate).
  - NOTE for Laptops: For full-disk encryption XTS-AES-128 (with 256 bit key) or XTS-AES-256 (with 512 bit key) is acceptable. For both GitLab-approved laptop scenarios for team members (Apple running MacOS or a Linux-based laptop running Ubuntu) one of these two algorithms is automatically pre-chosen and is acceptable when setting up full disk encryption on a laptop.
- Digital Signatures - Digital signatures MUST use ML-DSA or SLH-DSA, alone or in a standardized composite with a classical algorithm. ML-DSA-44 is the minimum parameter set. Environments that must meet CNSA 2.0 MUST use ML-DSA-87.
  - Where no post-quantum signature option exists for a use case, RSA with a key size of at least 3072 bits, or ECDSA with P-384 or P-521, MAY be used.
  - RSA with a key size below 3072 bits, ECDSA with curves smaller than P-384, and EdDSA (Ed25519 and Ed448) MUST NOT be used on their own.
  - The classical component of a composite signature is not restricted by the minimums above.
  - ML-DSA can only be used in a FIPS environment if it is using a FIPS-certified cryptographic module. For more information see this section.
  - SLH-DSA is a NIST-approved quantum safe algorithm. SLH-DSA's strength lies in functioning as a replacement of digital signatures based only on known-strong hash function design. It replaces stateful hash-based signatures such as LMS and XMSS with a probabilistic construction and does not rely on math such as discrete log or lattices. Just note that SLH-DSA can only be used in a FIPS environment if it is using a FIPS-certified cryptographic module. For more information see this section. Generally ML-DSA is preferred to SLH-DSA except for applications with a long time-horizon or tight hardware constraints (such as embedded contexts).
- SSH - SSH key exchange, host keys, and user keys MUST meet the Key Exchange and Digital Signatures requirements above. For SSH key exchange, the approved hybrids are `mlkem768x25519-sha256`, `mlkem768nistp256-sha256`, and `mlkem1024nistp384-sha384`. For host and user authentication, the approved composite is `ssh-mldsa44-ed25519`. No approved SSH authentication algorithm uses ML-DSA-87, so environments that must meet CNSA 2.0 require an exception for SSH authentication.
- Hash Functions - The SHA-2 family of hash algorithm, with SHA-256 as the minimum. Ideally SHA-384 or higher would be better, although there might be less support particularly in third party software.
  - It should be noted that while SHA-1 is FIPS 140-2 compliant, per NIST SP 800-53 Rev 5 Baselines it is not allowed. This is per SP-800-57 section 5.6.1.2, SP-800-131 section 9 table 8, and SP-800-107 section 4.
  - It should be noted that SHA-2-256+ and SHA-3-256+ are considered quantum resistant.
- MAC - MAC (Message Authentication Code) is usually implemented to authenticate messages as unaltered after transmission. A MAC is to only be used in conjunction with an approved algorithm, and with the following parameters:
  - HMAC, KMAC. Only with a key length equal to or greater than 128 bits.
  - CMAC, GMAC. Only in conjunction with AES; HMAC is generally preferred to CMAC. GMAC should not be used for general purposes.
- Random Number Generation - True random number generation is not required, but a high level of randomization is still important. The preference is to use pseudo-random number generation using `/dev/random`. While `/dev/urandom` is not as secure, historically it performed quicker on much older systems. When the underlying operating system is running in FIPS mode, calls to `/dev/urandom` are directed to `/dev/random`, and starting with Linux kernel version 5.18 both `/dev/random` and `/dev/urandom` will function the same anyway. Therefore the standard is `/dev/random`.
- Password Hashes - Currently the GitLab product uses the popular Bcrypt algorithm for user account password hashing by default. Bcrypt is not an approved FIPS 140-2 algorithm, so development engineers have added support for PBKDF2+SHA512 starting with GitLab version 15.2 via feature flags, and starting with 15.6 it is available when FIPS-mode is enabled. More details are available here. Key stretching is used for both algorithms, with Bcrypt's factor set to 13 (as of GitLab version 18.0) and PBKDF2+SHA512's factor set to 20,000. Passwords should be salted with a unique salt using one of the approved cryptographic one-way hashes above before Bcrypt or PBKDF2+SHA512 are used, as this will further strengthen the password hash against brute force and dictionary style attacks.
- Note on Older/Alternate Algorithms - Notes on a few other popular algorithms:
  - DSA is no longer an approved algorithm per FIPS 186-5 and is largely regarded as a weak cipher.
  - SHA-1 - For hashing algorithms, SHA-1 is allowed for non-cryptographic functions (such as a checksum). It is not allowed for digital signature generation. For digital signature validation, SHA-1 is allowed. For non-digital-signature applications, SHA-1 is allowed if collision resistance is not required, such as an initialization vector of a block cipher that doesn't require randomization. For more details on SHA-1 usage, refer to NIST SP 800-131A Rev 3, especially section 9 on key derivation methods. As SHA-1 will eventually no longer be allowed in various standards in the future, use SHA-256 whenever possible. SHA‑1 and 224‑bit hash variants (including SHA‑224, SHA‑512/224, SHA3‑224) are only permitted for strictly legacy verification scenarios and MUST NOT be used to apply new cryptographic protection, in line with NIST SP 800‑131A Rev.3’s retirement schedule.
  - MD5 - Previously, MD5 was allowed for non-cryptographic functions. However as a result of initial audit findings from May 2, 2022 MD5 is no longer allowed, whether the function is cryptographic or not. For FIPS compliance MD5 cannot be used at all.

### Post-Quantum Cryptography

Quantum computing allows for advanced mathematical calculations, and as quantum-based computers evolve and become more powerful, there is a danger of certain algorithms being able to be broken or "cracked" - namely a number of algorithms that use a form of factoring large numbers as a part of the cracking effort. So there is concern that when this point is reached, many cryptographic algorithms will no long be considered secure. Using Shor's algorithm (and it's variants) running on a cryptographically relevant quantum computer (CRQC) can break the asymmetric algorithms (RSA, ECDSA, and so on), hence the danger. Additionally, using Grover's algorithm on a CRQC can "weaken" symmetric algorithms, where AES-128 is weakened to the equivalent of AES-64 and so on. This is in part why AES-128 has fallen out of favor and AES-256 is considered the minimum. Ideally one could run AES-384 or AES-512 for even more strength, but while it is the same AES algorithm, running it with 384 or 512 bits was not a part of the approved AES recommendations from NIST.

In December 2026 the NSA advised an immediate acceleration of the transition to post-quantum cryptography, citing discoveries disclosed by frontier AI companies that affect the security of some cryptography in use today. The risk to classical asymmetric algorithms therefore no longer depends only on the arrival of a CRQC. The NSA's accompanying advisory, Immediate Actions to Push Toward Post-Quantum, accepts hybrid key exchange and names the CNSA 1.0 algorithms as an interim measure where post-quantum algorithms cannot yet be deployed.

The current scenario is often referred to as "Post Quantum Cryptography", or PQC for short. This differs from Quantum Cryptography: the former runs on present computing hardware while the latter requires specialized quantum-aware hardware (sometimes also referred to as quantum key distribution (QKD)). Another concept to keep in mind is the threat of what is referred to as "harvest-now, decrypt later". If encrypted information is intended on remaining secret for around 5 to 10 years from 2026, it is highly recommended that the use of cryptographically-approved quantum safe algorithms be implemented as soon as possible.

GitLab's adoption of the NIST PQC Algorithms follows these rules:

- As of August 13, 2024 NIST published the final versions of FIPS 203, FIPS 204, and FIPS 205. The post-quantum algorithms referenced in these standards are approved for use. Any use of these algorithms in a FIPS environment MUST use a FIPS-certified cryptographic module that includes them.
- The parameters GitLab will support for quantum algorithms include those listed in Commercial National Security Algorithm Suite (CNSA) version 2.0. A summary can be found here, and these are noted in the references to parameters in the algorithm standards mentioned above.
- Hybrid key exchange and composite signatures, which combine a post-quantum algorithm with a classical algorithm, are approved where the construction is standardized. The post-quantum component MUST be an algorithm approved in this standard.
- Existing uses of classical asymmetric algorithms that do not meet the requirements in the Algorithmic Standards are deprecated.
- Not all variations of configurations will be tested in certain specific scenarios. For example in a standalone instance of GitLab there are currently no plans for extensive testing of every possible SSL configuration, as configuration options (like all optional features) will be up to GitLab customers' standards and needs.

## Exceptions

Exceptions to this policy will be tracked as per the Information Security Policy Exception Management Process.

## References

- Controlled Document Procedure
