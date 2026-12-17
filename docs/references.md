# 资料来源与适用范围

以下资料用于核对数学背景、规范语境和外部工具用法。项目性能结论只来自本地真实运行数据。资料核对日期：2026-10-22；引用的标准版本按其正式名称注明。

1. Alfred J. Menezes, Paul C. van Oorschot, Scott A. Vanstone. *Handbook of Applied Cryptography*, Chapter 3, “Number-Theoretic Reference Problems”. [作者团队公开的章节 PDF](https://cacr.uwaterloo.ca/hac/about/chap3.pdf)，[章节目录](https://cacr.uwaterloo.ca/hac/about/toc/toc3.html)。用于整数分解、试除、ρ、p−1、ECM 与平方同余类算法的基础背景。年代较早的具体性能范围不作为当代软件基准。

2. Richard P. Brent. “An Improved Monte Carlo Factorization Algorithm.” *BIT* 20 (1980), 176–184. [作者公开 PDF](https://maths-people.anu.edu.au/~brent/pd/rpb051i.pdf)。用于 Brent/Floyd 对照和 ρ 随机模型背景；论文的历史加速比例不是本平台实测加速比例。

3. H. C. Williams. “A p+1 Method of Factoring.” *Mathematics of Computation* 39(159) (1982), 225–234. [出版 DOI](https://doi.org/10.1090/S0025-5718-1982-0658227-7)。这是 p+1 方法原始文献入口；本次出版站点全文访问受限，未以未读全文中的细节或数值作为本项目证据。Lucas 递推由源码与直接递推测试独立核验。



6. Elaine Barker. *NIST Special Publication 800-57 Part 1 Revision 5: Recommendation for Key Management, Part 1—General*, May 2020. [NIST 正式发布页](https://csrc.nist.gov/pubs/sp/800/57/pt1/r5/final)，[正式 PDF](https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-57pt1r5.pdf)。仅作为规范安全强度和密钥管理背景。文档表格中的 RSA 位数对应不能由本平台 64–160 位实验自行推导，也不是特定系统的安全认证。

7. PARI/GP Development Team. *User's Guide*, version 2.17.0. [官方用户手册](https://pari.math.u-bordeaux1.fr/pub/pari/manuals/2.17.0/users.pdf)。用于 `factor`/`factorint` 与概率素性、额外证明之间的区别。工具未随项目捆绑；应以用户实际安装版本的文档为准。

8. YAFU project. [官方源码仓库与 README](https://github.com/bbuhrow/yafu)。用于外部整数分解工具接口与安装资料；项目本身没有复制其算法实现或捆绑可执行文件。

## 引用与结论口径

源码中的数学等式、因子乘积和测试样本由程序精确计算检查。文献用于帮助理解方法，不能替代“该算法在该机器上实际运行”的证据。未访问到的原文已明确标注，未编造页码、引文或性能结果。
