---
license: CC-BY-NC-ND
audio:
  audio-classification: {}
tags:
  - music
  - art
---

# Intro 简介
## Original Content 原始内容
The original dataset is created by [[1]](https://link.springer.com/content/pdf/10.1007/978-981-13-8707-4_5.pdf), with no evaluation provided. The original CTIS dataset contains recordings from 287 varieties of Chinese traditional instruments, reformed Chinese musical instruments, and instruments from ethnic minority groups. Notably, some of these instruments are rarely encountered by the majority of the Chinese populace. The dataset was later utilized by [[2]](https://ietresearch.onlinelibrary.wiley.com/doi/pdf/10.1049/ccs2.12047) for Chinese instrument recognition, where only 78 instruments—approximately one-third of the total instrument classes—were used.

原始数据集来源于 [中国传统乐器音响数据集](https://ccmusic-database.github.io/database/ctis.html)，包含了 200 多种中国传统乐器、改良的中国乐器以及少数民族乐器的录音。特别值得注意的是，其中一些乐器在中国大众中很少见。

## Integration 集成
We begin by performing data cleaning to remove recordings without specific instrument labels. Additionally, recordings that are not instrumental sounds, such as interview recordings, are removed to enhance usability. The filtered dataset contains recordings of 209 types of Chinese traditional musical instruments. Compared to the original 287 instrument types, 78 were removed. Among the remaining instruments, seven have two variants each, and one instrument, Yangqin, has four variants. We treat variants as separate classes, thus 219 labels are included at last.

In the original dataset, the Chinese character label for each instrument was represented by the folder name housing its audio files.
During integration, we add Chinese pinyin label to make the dataset more accessible to researchers who are not familiar in Chinese.
Then, we've reorganized the data into a dictionary with five columns, which includes: audio with a sampling rate of 44,100 Hz, pre-processed mel spectrogram, numerical label, instrument name in Chinese, and instrument name in Chinese pinyin. The provision of mel spectrograms primarily serves to enhance the visualization of the audio in the [viewer](https://www.modelscope.cn/datasets/ccmusic-database/CTIS/dataPeview). For the remaining datasets, these mel spectrograms will also be included in the integrated data structure. The total data number is 4,956, with a duration of 32.63 hours. The average duration of the recordings is 23.7 seconds.

We have constructed the [default subset](#usage-快速使用) of the current integrated version of the dataset. Building on the default subset, we applied silence removal with a threshold of top_db=40 to the audio files, converting them into mel, CQT, and chroma spectrograms. The audio was then segmented into 2-second clips, with segments shorter than 2 seconds padded using circular padding. This process resulted in the construction of the [eval subset](#usage-快速使用) for dataset evaluation experiments.

相比于原始数据，在数据处理阶段，我们对音频进行了数据清洗，并将清洗后的音频转换为 mel 频谱。此外，我们从音频文件夹和文件名中提取了蕴含的标签和乐器中文名称列，并增加了乐器的汉语拼音列。最终，我们将原始音频、 mel 频谱、乐器种类标签、乐器中文名和乐器拼音统一对齐，集成到同一个可视化的数据表中，经过数据处理后我们构建了当前集成版数据集的 [默认子集](#usage-快速使用)，其数据结构可以在 [数据预览](https://www.modelscope.cn/datasets/ccmusic-database/CTIS/dataPeview) 中查看。在默认子集的基础上，我们对音频应用了 top_db=40 阈值的静音去除处理，并分别将其转换为 mel、CQT 和 chroma 频谱。随后将音频按 2 秒切割，不足 2 秒的部分通过循环填充进行补全，从而构造出 [评估子集](#usage-快速使用)，用于数据集的校验。

## Statistics 统计
| ![](https://www.modelscope.cn/datasets/ccmusic-database/CTIS/resolve/master/data/ctis_bar.jpg) | ![](https://www.modelscope.cn/datasets/ccmusic-database/CTIS/resolve/master/data/ctis_cls.jpg) |
| :--------------------------------------------------------------------------------------------: | :--------------------------------------------------------------------------------------------: |
|                                           **Fig. 1**                                           |                                           **Fig. 2**                                           |
 
Due to the large number of categories in this dataset, we are unable to provide the audio duration per category and the proportion of audio clips by category, as we have done for the other datasets. Instead, we provide a chart showing the distribution of the number of audio clips across different durations, as shown in **Fig. 1**. A second graph, shown in **Fig. 2**, shows the distribution of instrument categories over various durations. From **Fig. 1**, 3611 clips (73%) are concentrated in the range 0-27.5 s, with a steep drop in the number of samples in longer durations. In **Fig. 2**, about half of the instruments, totaling 117, have a duration of less than 437 seconds, while 102 instruments have a duration greater than this number. After the total duration exceeds 881 seconds, the number of instruments drops sharply. This indicates that the dataset has a certain degree of class imbalance.

|                 Statistical items 统计项                  |       Values 值       |
| :-------------------------------------------------------: | :-------------------: |
|                   Total count 总数据量                    |        `4956`         |
|               Total duration(s) 总时长(秒)                | `117482.75025085056`  |
|               Mean duration(s) 平均时长(秒)               | `23.705155417847124`  |
|               Min duration(s) 最短时长(秒)                | `0.27639583333333334` |
|               Max duration(s) 最长时长(秒)                |  `494.2522902494331`  |
|                 Instrument types 乐器种类                 |         `209`         |
|                   Label Numbers 标签数                    |         `219`         |
|              Eval subset total 评估子集总量               |        `43054`        |
|   Class with the longest audio duartion 最长总时长类别    |        `中阮`         |
| Class in the longest audio duartion interval 最长时长类别 |        `箜篌`         |

## Usage 快速使用
:modelscope-code[]{type="sdk"}

## Clone with HTTP 下载
```bash
GIT_LFS_SKIP_SMUDGE=1 
```

:modelscope-code[]{type="git"}

## Mirror 镜像
<https://huggingface.co/datasets/ccmusic-database/CTIS>

## Evaluation 评估
[1] [Liang, Xiaojing et al. “Constructing a Multimedia Chinese Musical Instrument Database.” Lecture Notes in Electrical Engineering (2019): n. pag.](https://link.springer.com/content/pdf/10.1007/978-981-13-8707-4_5.pdf)<br>
[2] [Li, R., & Zhang, Q. (2022). Audio recognition of Chinese traditional instruments based on machine learning. Cogn. Comput. Syst., 4, 108-115.](https://ietresearch.onlinelibrary.wiley.com/doi/pdf/10.1049/ccs2.12047)<br>
[3] <https://www.modelscope.cn/models/ccmusic-database/CTIS><br>
[4] [Li Z, Liang X, Liu J, et al. DCMI: A Database of Chinese Musical Instruments[J].](https://dlfm.web.ox.ac.uk/sites/default/files/dlfm/documents/media/zijin-et-al-dcmi.pdf)

## Cite 引用
```bibtex
@inproceedings{10.1007/978-981-13-8707-4_5,
  author    = {Xiaojing Liang and Zijin Li and Jingyu Liu and Wei Li and Jiaxing Zhu and Baoqiang Han},
  booktitle = {Proceedings of the 6th Conference on Sound and Music Technology (CSMT)},
  pages     = {53-60},
  publisher = {Springer Singapore},
  address   = {Singapore},
  title     = {Constructing a Multimedia Chinese Musical Instrument Database},
  year      = {2019}
}
```

<div style="display:none">