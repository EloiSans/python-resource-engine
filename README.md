# Repository Coverage

[Full report](https://htmlpreview.github.io/?https://github.com/EloiSans/python-resource-engine/blob/python-coverage-comment-action-data/htmlcov/index.html)

| Name                                                                                                     |    Stmts |     Miss |   Branch |   BrPart |   Cover |   Missing |
|--------------------------------------------------------------------------------------------------------- | -------: | -------: | -------: | -------: | ------: | --------: |
| adapters/resource-engine-aws/src/resource\_engine\_aws/\_\_init\_\_.py                                   |       11 |        1 |        2 |        1 |     85% |        39 |
| adapters/resource-engine-aws/src/resource\_engine\_aws/\_sql.py                                          |       20 |        7 |       12 |        6 |     59% |12, 14, 16, 18, 20-21, 23 |
| adapters/resource-engine-aws/src/resource\_engine\_aws/athena.py                                         |       90 |       13 |       36 |        4 |     82% |43, 46-52, 97, 112-113, 146-147 |
| adapters/resource-engine-aws/src/resource\_engine\_aws/dynamodb.py                                       |      171 |       17 |       60 |       12 |     87% |56, 60, 67, 69, 71, 84, 88, 90, 124, 158-159, 196, 199-200, 222-223, 267-\>266, 270 |
| adapters/resource-engine-aws/src/resource\_engine\_aws/eventbridge.py                                    |       34 |        4 |       10 |        0 |     91% |     60-63 |
| adapters/resource-engine-aws/src/resource\_engine\_aws/ses.py                                            |       58 |        9 |       18 |        3 |     82% |72, 73-\>78, 93-94, 112-113, 143-149 |
| adapters/resource-engine-aws/src/resource\_engine\_aws/sns.py                                            |       34 |        9 |        8 |        3 |     71% |49-50, 61-64, 66-67, 69 |
| adapters/resource-engine-aws/src/resource\_engine\_aws/sqs.py                                            |       36 |        7 |        8 |        2 |     80% |70-73, 75-76, 78 |
| adapters/resource-engine-aws/src/resource\_engine\_aws/sqs\_source.py                                    |       45 |        6 |        6 |        1 |     86% |24-25, 29-30, 80-81 |
| adapters/resource-engine-azure/src/resource\_engine\_azure/\_\_init\_\_.py                               |        9 |        1 |        2 |        1 |     82% |        30 |
| adapters/resource-engine-azure/src/resource\_engine\_azure/blob.py                                       |       91 |       13 |       14 |        3 |     85% |64, 87-88, 89-\>91, 97, 113-114, 124-125, 141-142, 154-155, 163 |
| adapters/resource-engine-azure/src/resource\_engine\_azure/cosmos.py                                     |      211 |       26 |       78 |       11 |     87% |69, 71, 76, 86, 107-110, 114-115, 133, 135, 157, 198-199, 211, 239-240, 256, 298-301, 320-322 |
| adapters/resource-engine-azure/src/resource\_engine\_azure/eventgrid.py                                  |       61 |        2 |       16 |        1 |     96% |85-\>87, 104-105 |
| adapters/resource-engine-azure/src/resource\_engine\_azure/servicebus.py                                 |       34 |        1 |        8 |        1 |     95% |        58 |
| adapters/resource-engine-azure/src/resource\_engine\_azure/servicebus\_source.py                         |       30 |        2 |       10 |        2 |     90% |    15, 17 |
| adapters/resource-engine-cedar/src/resource\_engine\_cedar/engine.py                                     |      135 |       11 |       56 |        9 |     90% |33, 42, 47, 93-94, 123-\>125, 151, 160-161, 176-177, 187-\>185, 202 |
| adapters/resource-engine-cedar/src/resource\_engine\_cedar/schema.py                                     |      118 |        6 |       60 |        5 |     94% |52, 73-74, 106, 111, 115 |
| adapters/resource-engine-cedar/src/resource\_engine\_cedar/translate.py                                  |      148 |       26 |       84 |       17 |     79% |66, 79, 83, 110, 116, 122, 128, 139, 141-143, 148, 151, 165, 168, 172, 174, 183, 189-194, 203-204 |
| adapters/resource-engine-clamav/src/resource\_engine\_clamav/\_\_init\_\_.py                             |       72 |        3 |       14 |        1 |     95% |66, 70, 110 |
| adapters/resource-engine-gcp/src/resource\_engine\_gcp/\_\_init\_\_.py                                   |        9 |        1 |        2 |        1 |     82% |        29 |
| adapters/resource-engine-gcp/src/resource\_engine\_gcp/firestore.py                                      |      230 |       28 |      102 |       15 |     86% |60, 71, 73, 75, 91, 93, 141, 146-149, 156, 158-159, 165, 170-174, 241, 306-307, 374-375, 426-427, 433 |
| adapters/resource-engine-gcp/src/resource\_engine\_gcp/pubsub.py                                         |       27 |        5 |       10 |        1 |     73% |     50-54 |
| adapters/resource-engine-gcp/src/resource\_engine\_gcp/pubsub\_source.py                                 |       55 |        4 |        6 |        2 |     90% |56-57, 71-\>exit, 81-\>exit, 112-113 |
| adapters/resource-engine-gcp/src/resource\_engine\_gcp/storage.py                                        |      152 |       50 |       38 |       10 |     65% |41-54, 106, 116-117, 131, 140-152, 159, 161-\>164, 190, 194, 201, 218, 225, 230, 235-\>222, 248-279, 284-286, 291-297 |
| adapters/resource-engine-http/src/resource\_engine\_http/audit.py                                        |       67 |        1 |       20 |        2 |     97% |108-\>110, 122 |
| adapters/resource-engine-http/src/resource\_engine\_http/auth.py                                         |       45 |        1 |        8 |        1 |     96% |        61 |
| adapters/resource-engine-http/src/resource\_engine\_http/email.py                                        |      160 |       10 |       60 |       22 |     85% |48-49, 69-\>71, 122-\>124, 124-\>126, 126-\>131, 138-139, 166, 168-169, 202-\>204, 204-\>206, 207-\>209, 209-\>211, 217-\>219, 220-\>222, 222-\>226, 224-\>226, 226-\>231, 258-259, 265, 320-\>322, 322-\>324, 324-\>326, 327-\>329, 329-\>339 |
| adapters/resource-engine-http/src/resource\_engine\_http/engines.py                                      |      181 |       39 |       82 |       26 |     75% |39, 41, 45, 47, 49-51, 53, 60, 67-70, 104, 106, 109, 134-135, 153-154, 162-163, 173, 175, 177, 179, 183-184, 186, 194, 201, 205, 209, 211, 264, 283, 296, 312-313 |
| adapters/resource-engine-http/src/resource\_engine\_http/pdf.py                                          |       25 |        2 |        0 |        0 |     92% |     69-70 |
| adapters/resource-engine-http/src/resource\_engine\_http/rest.py                                         |      127 |        3 |       14 |        2 |     96% |145, 188-\>exit, 212-213 |
| adapters/resource-engine-http/src/resource\_engine\_http/soap.py                                         |      101 |        4 |        8 |        1 |     95% |114-115, 119, 194 |
| adapters/resource-engine-http/src/resource\_engine\_http/tika.py                                         |       42 |        2 |        8 |        1 |     94% |75-\>77, 86-87 |
| adapters/resource-engine-http/src/resource\_engine\_http/webhook.py                                      |       51 |        2 |        6 |        0 |     96% |     85-86 |
| adapters/resource-engine-jinja/src/resource\_engine\_jinja/\_\_init\_\_.py                               |      102 |        7 |       16 |        4 |     91% |113, 160-\>159, 181-183, 196, 204, 208 |
| adapters/resource-engine-oidc/src/resource\_engine\_oidc/introspection.py                                |      119 |        7 |       36 |        8 |     90% |107-\>111, 127, 156, 174, 176, 183, 190-191, 198-\>200, 200-\>exit |
| adapters/resource-engine-oidc/src/resource\_engine\_oidc/providers.py                                    |       87 |        2 |       22 |        2 |     96% |  193, 303 |
| adapters/resource-engine-oidc/src/resource\_engine\_oidc/sender.py                                       |      130 |        6 |       54 |        5 |     94% |69, 138, 142, 151, 200, 208 |
| adapters/resource-engine-oidc/src/resource\_engine\_oidc/verifier.py                                     |      123 |       16 |       24 |        2 |     88% |91-94, 105, 144, 157-161, 188, 195-198 |
| adapters/resource-engine-opa/src/resource\_engine\_opa/bundle.py                                         |       47 |        0 |       12 |        1 |     98% |  97-\>105 |
| adapters/resource-engine-opa/src/resource\_engine\_opa/engine.py                                         |       61 |        3 |       20 |        1 |     95% |96, 119-120 |
| adapters/resource-engine-opa/src/resource\_engine\_opa/ucast.py                                          |       39 |        3 |       22 |        3 |     90% |36, 49, 52 |
| adapters/resource-engine-openfga/src/resource\_engine\_openfga/engine.py                                 |      117 |       14 |       44 |        4 |     86% |29-34, 88-\>94, 129, 150, 197-198, 222-223, 234-235 |
| adapters/resource-engine-openfga/src/resource\_engine\_openfga/tuples.py                                 |       30 |        0 |        4 |        2 |     94% |47-\>exit, 52-\>exit |
| adapters/resource-engine-opentelemetry/src/resource\_engine\_opentelemetry/tracing.py                    |       49 |        3 |        8 |        4 |     88% |41-\>exit, 52, 106, 113 |
| adapters/resource-engine-rabbitmq/src/resource\_engine\_rabbitmq/source.py                               |       46 |        0 |       14 |        1 |     98% | 84-\>exit |
| adapters/resource-engine-rabbitmq/src/resource\_engine\_rabbitmq/topology.py                             |       26 |        1 |        6 |        2 |     91% |42-\>52, 53 |
| adapters/resource-engine-redis/src/resource\_engine\_redis/\_\_init\_\_.py                               |       54 |        0 |       10 |        1 |     98% |118-\>exit |
| adapters/resource-engine-s3/src/resource\_engine\_s3/store.py                                            |      108 |        9 |       32 |        7 |     89% |36-\>38, 73, 115-\>124, 138, 155, 166, 183-184, 187, 200-201, 219-\>221 |
| adapters/resource-engine-sap/src/resource\_engine\_sap/advanced\_event\_mesh.py                          |       40 |        0 |        8 |        3 |     94% |99-\>101, 101-\>103, 105-\>107 |
| adapters/resource-engine-sap/src/resource\_engine\_sap/destinations.py                                   |      121 |        6 |       38 |        7 |     91% |54-\>57, 55-\>54, 58-\>74, 67-\>66, 135, 150-151, 182-183, 184-\>178, 224 |
| adapters/resource-engine-sap/src/resource\_engine\_sap/event\_mesh\_source.py                            |       53 |        3 |       14 |        2 |     93% |67-68, 78, 102-\>101 |
| adapters/resource-engine-sap/src/resource\_engine\_sap/odata.py                                          |      262 |       24 |      104 |       28 |     86% |83-84, 86, 88, 90, 92, 94, 101, 103, 109, 113, 118, 144, 146, 148, 153, 160, 168, 174, 176, 184, 189, 225-\>227, 318-\>exit, 340-\>342, 348, 391, 413-\>415, 426-\>428 |
| adapters/resource-engine-sentry/src/resource\_engine\_sentry/\_\_init\_\_.py                             |       38 |        1 |       14 |        3 |     92% |78-\>exit, 91-\>93, 100 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/ai/example.py                           |       16 |        8 |        4 |        0 |     40% |     53-60 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/ai/installer.py                         |      238 |        5 |       96 |        5 |     97% |231-\>233, 270, 288-289, 303, 323, 415-\>414 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/cli.py                                  |      606 |       56 |      128 |       16 |     89% |38, 126, 149, 150-\>153, 153-\>155, 157-160, 208-210, 236-267, 306-\>308, 310-315, 338, 343-\>347, 345-\>347, 418-419, 644-649, 657, 685-688, 726, 767-773, 790, 794-796, 1109 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/consumer\_scaffold.py                   |      400 |       51 |      186 |       42 |     83% |53-59, 63-64, 69, 102, 107, 139-140, 146, 158, 165, 208, 211, 219, 221, 229, 234, 237, 268, 277, 302-\>304, 325-326, 333, 339-346, 353, 360, 372-373, 395, 399-402, 415, 423-424, 437, 439, 446, 453-\>452, 455-\>457, 507, 525, 547-\>549, 571, 594-\>596, 598-\>600, 606 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/contracts.py                            |      256 |       29 |      138 |       27 |     85% |76-77, 88, 99, 108, 114, 116, 118, 120, 123-125, 139, 150-151, 155-156, 163, 169-171, 196, 208, 283, 328-\>exit, 380-\>379, 382, 388-\>387, 390, 405, 436-437, 440-\>447, 449-\>413, 453-\>455 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/declarations\_check.py                  |       54 |        2 |       26 |        3 |     94% |53, 81-\>44, 106 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/documentation/docstrings.py             |       36 |        2 |        8 |        0 |     95% |     46-47 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/documentation/generators/ai\_context.py |       57 |        5 |       42 |        5 |     90% |21, 30-32, 99, 106-\>114, 114-\>121 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/documentation/generators/json.py        |        5 |        1 |        0 |        0 |     80% |        12 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/documentation/generators/markdown.py    |      312 |       20 |      164 |       15 |     91% |70, 125, 322-330, 331-\>340, 351, 356-369, 534, 536, 541-\>543, 543-\>537, 573, 583, 587-\>589, 589-\>584, 678-\>680 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/documentation/generators/site.py        |      167 |        1 |       40 |        2 |     99% |95, 159-\>161 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/documentation/i18n.py                   |      117 |       43 |       56 |        0 |     58% |54-56, 71, 139-179, 185 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/documentation/introspector.py           |      236 |       14 |      114 |       11 |     92% |82-84, 362-\>361, 379-\>378, 414, 420, 425, 458-\>462, 467, 472-\>464, 505-506, 512-\>509, 533-536, 555 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/documentation/model.py                  |      203 |        1 |        0 |        0 |     99% |       302 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/documentation/validator.py              |       69 |        0 |       42 |        2 |     98% |66-\>64, 125-\>123 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/emails.py                               |       93 |        2 |       40 |        3 |     96% |134-\>132, 154, 158 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/events\_check.py                        |       65 |        2 |       40 |        5 |     93% |80-\>78, 99, 103, 112-\>111, 114-\>111 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/gates\_check.py                         |       61 |        4 |       20 |        2 |     93% |63, 65, 113-114 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/hooks\_check.py                         |      158 |       16 |       66 |        7 |     90% |79-\>77, 113, 129, 133, 140, 156, 163, 175-\>177, 222-223, 230-231, 253-254, 256, 262, 280-281 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/i18n.py                                 |      167 |       10 |       60 |       11 |     90% |77, 113-114, 167, 204-205, 238, 241, 245, 260-\>258, 282-\>287, 306, 307-\>exit |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/loader.py                               |       60 |        3 |       26 |        4 |     92% |25-\>20, 55, 72, 90 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/logic\_check.py                         |       75 |        3 |       48 |        5 |     93% |55-\>53, 60, 85, 89, 102-\>101 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/mcp\_server.py                          |      246 |       31 |       84 |       11 |     84% |93-96, 107, 230-\>234, 237-241, 254, 269-\>271, 273-\>275, 279-281, 290-\>292, 303, 305, 307, 312-317, 321-325, 334, 336, 655-\>657, 676-677 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/scaffold.py                             |      264 |       15 |       98 |       11 |     92% |135, 138, 160, 162, 210, 664, 716-720, 729-\>732, 747, 753, 759-\>761, 790-791 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/scaffold\_parts.py                      |      324 |       42 |      134 |       27 |     84% |88, 93, 98-99, 111-113, 119-121, 163, 181-\>183, 210-211, 217, 341, 354, 358, 405, 407, 418, 424, 426, 451, 464, 467-468, 488, 492-494, 505-\>518, 513-\>507, 515-516, 518-\>530, 526-527, 555, 557, 576, 596-597, 615, 625-626 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/source\_edit.py                         |      261 |       35 |      102 |       25 |     82% |60-62, 83-84, 91, 114, 118-125, 136, 143, 159, 185, 203, 204-\>212, 249, 261, 263, 276, 287-296, 313-\>312, 349, 376, 378-\>385, 384, 387, 400, 414 |
| packages/resource-engine-devtools/src/resource\_engine\_devtools/worker.py                               |       47 |        8 |       14 |        3 |     79% |28, 40-\>42, 54-60 |
| packages/resource-engine-fastapi/src/resource\_engine\_fastapi/access.py                                 |       45 |        0 |        6 |        1 |     98% | 73-\>exit |
| packages/resource-engine-fastapi/src/resource\_engine\_fastapi/auth.py                                   |       72 |        7 |       26 |        1 |     90% |29-33, 83-\>87, 89-90 |
| packages/resource-engine-fastapi/src/resource\_engine\_fastapi/authz.py                                  |       51 |        3 |        8 |        3 |     90% |63, 93, 96 |
| packages/resource-engine-fastapi/src/resource\_engine\_fastapi/caching.py                                |       72 |        3 |       24 |        4 |     91% |53-54, 74-\>77, 77-\>79, 100 |
| packages/resource-engine-fastapi/src/resource\_engine\_fastapi/documents.py                              |       67 |        1 |       14 |        4 |     94% |85-\>118, 104, 118-\>156, 207-\>209 |
| packages/resource-engine-fastapi/src/resource\_engine\_fastapi/email\_events.py                          |       32 |        3 |       10 |        1 |     90% | 35, 39-40 |
| packages/resource-engine-fastapi/src/resource\_engine\_fastapi/errors.py                                 |       77 |        2 |       28 |        3 |     95% |63, 116-\>123, 154 |
| packages/resource-engine-fastapi/src/resource\_engine\_fastapi/explorer/\_\_init\_\_.py                  |      156 |        3 |       54 |        5 |     96% |118, 163, 265-\>261, 386-\>388, 421, 430-\>exit |
| packages/resource-engine-fastapi/src/resource\_engine\_fastapi/explorer/data.py                          |       43 |        1 |       24 |        1 |     97% |        64 |
| packages/resource-engine-fastapi/src/resource\_engine\_fastapi/explorer/events.py                        |       80 |        6 |       24 |        6 |     88% |70, 120-\>143, 156-\>158, 160, 162-163, 166-167, 172-\>176 |
| packages/resource-engine-fastapi/src/resource\_engine\_fastapi/explorer/jobs.py                          |       60 |        1 |       10 |        1 |     97% |       100 |
| packages/resource-engine-fastapi/src/resource\_engine\_fastapi/exports.py                                |       63 |        2 |        8 |        2 |     94% |89-90, 99-\>101 |
| packages/resource-engine-fastapi/src/resource\_engine\_fastapi/i18n.py                                   |       32 |        0 |       10 |        1 |     98% |   47-\>53 |
| packages/resource-engine-fastapi/src/resource\_engine\_fastapi/router.py                                 |      293 |        2 |      104 |        6 |     98% |295, 430-\>436, 799-\>795, 840-\>842, 896, 1025-\>1029 |
| packages/resource-engine-fastapi/src/resource\_engine\_fastapi/versioning.py                             |       28 |        2 |       10 |        1 |     92% |     31-32 |
| packages/resource-engine-graphql/src/resource\_engine\_graphql/execution.py                              |      277 |       17 |      120 |       18 |     90% |60-64, 66-\>65, 118-\>109, 121-\>109, 136-\>138, 163, 209, 211, 225, 238, 244-\>246, 247-\>231, 250-\>231, 303, 313-\>315, 386, 389-390, 459-460, 473-\>475, 477, 483-\>exit |
| packages/resource-engine-graphql/src/resource\_engine\_graphql/http.py                                   |       64 |        8 |       16 |        5 |     84% |22, 76, 79, 81, 86, 99-100, 102 |
| packages/resource-engine-graphql/src/resource\_engine\_graphql/schema.py                                 |      474 |       30 |      186 |       26 |     91% |98, 108-109, 113-115, 123, 218, 229, 234, 238, 240, 252, 259, 261, 264, 313, 367, 481, 490, 530, 583-\>582, 585-\>582, 677, 770, 774, 834, 907-\>904, 942, 954, 964-965, 1030 |
| packages/resource-engine-graphql/src/resource\_engine\_graphql/ws.py                                     |      119 |       36 |       42 |       12 |     68% |50-51, 67-69, 77, 80-81, 84, 99-100, 105-108, 117-118, 123, 125-126, 130-131, 136-143, 145-153, 165-166, 172, 183 |
| packages/resource-engine-mcp/src/resource\_engine\_mcp/server.py                                         |      245 |       21 |       72 |        9 |     90% |72-73, 75, 109, 220-221, 257, 342-344, 399, 405-410, 434-\>444, 436-\>444, 483, 486-487, 497, 509-510 |
| packages/resource-engine-mcp/src/resource\_engine\_mcp/tools.py                                          |      308 |        5 |      106 |        9 |     97% |143, 146, 159-\>162, 175, 184, 191-\>193, 285, 477-\>479, 565-\>568 |
| packages/resource-engine-sqlalchemy/src/resource\_engine\_sqlalchemy/activity.py                         |      120 |        1 |       18 |        2 |     98% |228, 247-\>240 |
| packages/resource-engine-sqlalchemy/src/resource\_engine\_sqlalchemy/authz.py                            |       23 |        0 |        6 |        1 |     97% | 94-\>exit |
| packages/resource-engine-sqlalchemy/src/resource\_engine\_sqlalchemy/inbox.py                            |       29 |        1 |        6 |        2 |     91% |39, 47-\>exit |
| packages/resource-engine-sqlalchemy/src/resource\_engine\_sqlalchemy/migration\_checks.py                |      134 |       11 |       56 |        8 |     90% |82-83, 111, 121, 157, 170, 188-189, 191, 206, 208 |
| packages/resource-engine-sqlalchemy/src/resource\_engine\_sqlalchemy/migrations.py                       |       43 |        7 |        6 |        2 |     82% |39, 55-56, 64-73 |
| packages/resource-engine-sqlalchemy/src/resource\_engine\_sqlalchemy/outbox.py                           |       53 |        2 |       10 |        4 |     90% |59, 128, 137-\>exit, 145-\>exit |
| packages/resource-engine-sqlalchemy/src/resource\_engine\_sqlalchemy/polymorphism.py                     |       22 |        2 |        6 |        2 |     86% |    47, 51 |
| packages/resource-engine-sqlalchemy/src/resource\_engine\_sqlalchemy/repository.py                       |      122 |        5 |       54 |        5 |     94% |145, 161, 170, 175, 178 |
| packages/resource-engine-sqlalchemy/src/resource\_engine\_sqlalchemy/schema.py                           |       51 |        0 |       14 |        2 |     97% |149-\>151, 151-\>153 |
| packages/resource-engine-sqlalchemy/src/resource\_engine\_sqlalchemy/suppressions.py                     |       40 |        1 |        2 |        1 |     95% |        41 |
| packages/resource-engine-sqlalchemy/src/resource\_engine\_sqlalchemy/unit\_of\_work.py                   |       74 |        6 |       14 |        4 |     89% |46, 72-73, 81, 88, 96 |
| packages/resource-engine-sqlalchemy/src/resource\_engine\_sqlalchemy/views.py                            |       42 |        2 |       14 |        2 |     93% |    29, 49 |
| packages/resource-engine/src/resource\_engine/application/context.py                                     |       48 |        3 |        2 |        1 |     92% |101, 108-109 |
| packages/resource-engine/src/resource\_engine/application/hooks.py                                       |      129 |        4 |       40 |        3 |     96% |47, 96, 158, 229 |
| packages/resource-engine/src/resource\_engine/application/idempotency.py                                 |      139 |        5 |       40 |        6 |     94% |113, 124, 126, 130, 260, 272-\>267 |
| packages/resource-engine/src/resource\_engine/application/manager.py                                     |      972 |       45 |      338 |       29 |     94% |151, 160-\>162, 264, 350, 460, 488-489, 497, 506, 534-\>536, 563-565, 574-576, 663-664, 671, 714, 801, 914-915, 934-935, 1001, 1022, 1167-1168, 1214, 1271, 1332-1333, 1352, 1367, 1400, 1437, 1486-\>1487, 1499, 1798, 1872, 1877, 1899, 1902-\>1904, 1909, 1917, 1938-1939, 1954 |
| packages/resource-engine/src/resource\_engine/application/registry.py                                    |       69 |        3 |       20 |        2 |     94% |57, 123, 134 |
| packages/resource-engine/src/resource\_engine/application/relations.py                                   |      226 |        9 |       90 |        7 |     95% |100, 118, 138, 258, 327-328, 376, 409, 411 |
| packages/resource-engine/src/resource\_engine/application/resource.py                                    |      458 |       21 |      226 |       25 |     93% |210-\>209, 215-\>214, 235-\>229, 355, 387, 409, 412, 420, 423, 436, 439, 464, 480, 499, 501, 521, 544, 571, 763, 830, 839, 844, 889, 897-\>905, 976 |
| packages/resource-engine/src/resource\_engine/application/searching.py                                   |       76 |        1 |       24 |        1 |     98% |       149 |
| packages/resource-engine/src/resource\_engine/application/slots.py                                       |       37 |        4 |        8 |        4 |     82% |57, 59, 61, 63 |
| packages/resource-engine/src/resource\_engine/application/state\_machines.py                             |       88 |        5 |       16 |        3 |     92% |101, 136, 149-150, 156 |
| packages/resource-engine/src/resource\_engine/application/timers.py                                      |      142 |        3 |       34 |        2 |     97% |92, 264, 319 |
| packages/resource-engine/src/resource\_engine/application/transaction.py                                 |       44 |        3 |        2 |        0 |     93% |51, 54, 66 |
| packages/resource-engine/src/resource\_engine/application/views.py                                       |      106 |       10 |       54 |        7 |     87% |119-\>114, 130, 155-159, 171, 174, 204, 222 |
| packages/resource-engine/src/resource\_engine/audit/export.py                                            |      113 |        6 |       18 |        3 |     92% |61-\>63, 93, 107, 127-128, 131-132 |
| packages/resource-engine/src/resource\_engine/audit/history.py                                           |       86 |        4 |       42 |        4 |     92% |51-53, 76, 102-\>110, 108-\>102 |
| packages/resource-engine/src/resource\_engine/audit/janitor.py                                           |      151 |        7 |       58 |        3 |     94% |127-\>133, 154-\>159, 238, 243-247, 250 |
| packages/resource-engine/src/resource\_engine/audit/recorder.py                                          |       70 |        1 |       32 |        3 |     96% |55, 72-\>71, 78-\>77 |
| packages/resource-engine/src/resource\_engine/audit/seal.py                                              |      155 |        0 |       42 |        1 |     99% | 234-\>226 |
| packages/resource-engine/src/resource\_engine/audit/sink.py                                              |       39 |        1 |       12 |        1 |     96% |        32 |
| packages/resource-engine/src/resource\_engine/authz/apikeys.py                                           |      151 |        1 |       36 |        3 |     98% |136, 159-\>158, 277-\>282 |
| packages/resource-engine/src/resource\_engine/authz/catalog.py                                           |      152 |        3 |       74 |        4 |     97% |78, 88-\>103, 92, 255 |
| packages/resource-engine/src/resource\_engine/authz/conditions.py                                        |      276 |       45 |      158 |       21 |     82% |75, 84-97, 109, 118-120, 148-149, 155-156, 168-169, 173, 175-178, 181-182, 190, 192, 196, 219, 226, 228, 235, 237, 239, 241, 260-261, 270-271, 277, 369 |
| packages/resource-engine/src/resource\_engine/authz/config.py                                            |       32 |        2 |        6 |        2 |     89% |    68, 71 |
| packages/resource-engine/src/resource\_engine/authz/evaluator.py                                         |      212 |        3 |       90 |        3 |     98% |101-102, 182, 260-\>274, 275-\>288 |
| packages/resource-engine/src/resource\_engine/authz/external.py                                          |      132 |        8 |       60 |        7 |     91% |50, 55, 57, 59, 61, 198-199, 218 |
| packages/resource-engine/src/resource\_engine/authz/fields.py                                            |       27 |        2 |        8 |        2 |     89% |    23, 27 |
| packages/resource-engine/src/resource\_engine/authz/resources.py                                         |      138 |        3 |       40 |        5 |     96% |192, 230, 241, 247-\>248, 248-\>246 |
| packages/resource-engine/src/resource\_engine/authz/roles.py                                             |       54 |        2 |       16 |        1 |     96% |     72-73 |
| packages/resource-engine/src/resource\_engine/cache.py                                                   |       77 |        9 |       14 |        1 |     87% |57, 87-91, 125-128 |
| packages/resource-engine/src/resource\_engine/calls.py                                                   |       44 |        0 |        8 |        1 |     98% |   62-\>64 |
| packages/resource-engine/src/resource\_engine/capabilities.py                                            |       70 |        3 |       32 |        2 |     95% |122-124, 128-\>130, 132-\>134 |
| packages/resource-engine/src/resource\_engine/composite.py                                               |      156 |        8 |       34 |        7 |     91% |132-\>136, 153-\>157, 165, 170, 177, 198-\>192, 204-205, 240-242 |
| packages/resource-engine/src/resource\_engine/documents/content.py                                       |       32 |        0 |       12 |        1 |     98% |   21-\>20 |
| packages/resource-engine/src/resource\_engine/documents/janitor.py                                       |       55 |        2 |       14 |        3 |     93% |83, 84-\>86, 87 |
| packages/resource-engine/src/resource\_engine/documents/manager.py                                       |      335 |       22 |       76 |       14 |     91% |97-\>95, 99, 159, 187-188, 248-\>247, 383, 390, 446, 486, 526, 565, 582, 607, 610, 667, 687-691, 694-696 |
| packages/resource-engine/src/resource\_engine/documents/model.py                                         |       61 |        2 |        2 |        1 |     95% |     79-80 |
| packages/resource-engine/src/resource\_engine/documents/pipeline.py                                      |       48 |        2 |       12 |        2 |     93% |    65, 82 |
| packages/resource-engine/src/resource\_engine/documents/processors.py                                    |      143 |        7 |       50 |        5 |     94% |99-\>101, 119, 187, 227-228, 264, 270, 273 |
| packages/resource-engine/src/resource\_engine/email.py                                                   |      174 |       12 |       46 |        4 |     91% |272-275, 351-353, 366, 372, 378, 398-399 |
| packages/resource-engine/src/resource\_engine/errors.py                                                  |      145 |        0 |       12 |        2 |     99% |43-\>45, 59-\>61 |
| packages/resource-engine/src/resource\_engine/explorer.py                                                |       35 |        0 |       14 |        4 |     92% |79-\>81, 81-\>83, 83-\>87, 106-\>108 |
| packages/resource-engine/src/resource\_engine/exports.py                                                 |      314 |       19 |       88 |       14 |     92% |118, 121-\>99, 131, 133, 138, 145, 161-\>163, 169-171, 172-\>exit, 565, 574, 583-\>579, 598-601, 618, 644-647, 684-\>exit |
| packages/resource-engine/src/resource\_engine/generation.py                                              |       76 |        6 |       24 |        4 |     88% |66-69, 98, 130, 213-\>215 |
| packages/resource-engine/src/resource\_engine/i18n.py                                                    |      131 |        6 |       54 |        5 |     94% |110, 139, 142, 144, 153-\>155, 216, 231 |
| packages/resource-engine/src/resource\_engine/jobs.py                                                    |      211 |        7 |       60 |        8 |     94% |173, 202-203, 205, 242-243, 258-\>exit, 265-\>266, 277-\>exit, 319-\>exit, 325-\>exit, 332 |
| packages/resource-engine/src/resource\_engine/logs.py                                                    |       91 |        2 |       36 |        4 |     95% |98-\>97, 100-\>102, 145, 147 |
| packages/resource-engine/src/resource\_engine/messaging/asyncapi.py                                      |      199 |        5 |       78 |        5 |     96% |101-\>105, 104, 360-361, 383, 512 |
| packages/resource-engine/src/resource\_engine/messaging/consumer.py                                      |       72 |        1 |       24 |        2 |     97% |68-\>69, 134 |
| packages/resource-engine/src/resource\_engine/messaging/delivery.py                                      |       47 |        2 |        8 |        2 |     93% |40-\>exit, 86, 104 |
| packages/resource-engine/src/resource\_engine/messaging/envelope.py                                      |       83 |        6 |       30 |        4 |     89% |120, 122, 124, 129-131 |
| packages/resource-engine/src/resource\_engine/messaging/hub.py                                           |       86 |       10 |       20 |        2 |     89% |57, 100-101, 105-111, 132-133, 137-\>exit |
| packages/resource-engine/src/resource\_engine/messaging/inbound.py                                       |       39 |        2 |        6 |        0 |     96% |     56-57 |
| packages/resource-engine/src/resource\_engine/messaging/inspection.py                                    |       51 |        2 |        8 |        2 |     93% |    55, 72 |
| packages/resource-engine/src/resource\_engine/messaging/janitor.py                                       |       74 |        9 |       24 |        2 |     87% |87-\>84, 106-113, 128 |
| packages/resource-engine/src/resource\_engine/messaging/live.py                                          |       76 |        7 |       26 |        5 |     88% |93-94, 117, 125, 130, 132, 161 |
| packages/resource-engine/src/resource\_engine/messaging/processing.py                                    |      168 |        6 |       42 |        2 |     96% |248, 257-\>260, 266, 294-297 |
| packages/resource-engine/src/resource\_engine/messaging/publishing.py                                    |      147 |        5 |       32 |        4 |     95% |98, 195, 243, 263-264 |
| packages/resource-engine/src/resource\_engine/messaging/relay.py                                         |       52 |        7 |        8 |        1 |     80% | 43, 78-83 |
| packages/resource-engine/src/resource\_engine/messaging/worker.py                                        |       99 |       20 |       30 |        2 |     80% |28-29, 64, 141-147, 151-165 |
| packages/resource-engine/src/resource\_engine/nosql.py                                                   |      188 |       22 |       64 |       11 |     85% |52-53, 62-65, 73-76, 87-89, 95, 100-\>103, 179-181, 190, 201, 340, 342, 351, 363-\>365 |
| packages/resource-engine/src/resource\_engine/ports/identity.py                                          |       35 |        2 |        0 |        0 |     94% |    53, 56 |
| packages/resource-engine/src/resource\_engine/processes.py                                               |      200 |       11 |       62 |        7 |     93% |104, 170, 175, 186, 200, 307-\>exit, 367-371, 375, 388-\>390 |
| packages/resource-engine/src/resource\_engine/querying.py                                                |      170 |       12 |       54 |        7 |     91% |119, 123, 128, 133-134, 145, 167, 193-195, 265, 268 |
| packages/resource-engine/src/resource\_engine/ratelimit.py                                               |       95 |        4 |       28 |        3 |     93% |73-75, 173, 188-\>exit |
| packages/resource-engine/src/resource\_engine/reporting.py                                               |       86 |        6 |       32 |        3 |     92% |109, 150, 161-162, 190, 214 |
| packages/resource-engine/src/resource\_engine/schema\_examples.py                                        |       41 |        6 |       30 |        6 |     83% |20, 24, 26, 30, 42, 47 |
| packages/resource-engine/src/resource\_engine/templates.py                                               |       70 |        2 |       18 |        1 |     97% |   126-127 |
| packages/resource-engine/src/resource\_engine/tenancy.py                                                 |       33 |        1 |       16 |        1 |     96% |        34 |
| packages/resource-engine/src/resource\_engine/testing/activity.py                                        |       61 |        0 |       12 |        1 |     99% | 68-\>exit |
| packages/resource-engine/src/resource\_engine/testing/contracts.py                                       |      845 |        9 |       66 |        6 |     98% |90, 257, 409-410, 420, 432-433, 527, 763 |
| packages/resource-engine/src/resource\_engine/testing/memory.py                                          |      330 |        6 |       74 |        6 |     97% |359, 393, 402, 407, 412, 417, 504-\>503 |
| packages/resource-engine/src/resource\_engine/testing/storage.py                                         |       58 |        1 |       10 |        1 |     97% |        86 |
| packages/resource-engine/src/resource\_engine/tracing.py                                                 |       77 |        5 |       10 |        2 |     92% |82-86, 115-\>119 |
| packages/resource-engine/src/resource\_engine/translatable.py                                            |       27 |        2 |       12 |        2 |     90% |    50, 55 |
| packages/resource-engine/src/resource\_engine/versions.py                                                |       64 |        4 |       14 |        0 |     92% |116, 125-127 |
| **TOTAL**                                                                                                | **24051** | **1507** | **7446** |  **978** | **91%** |           |

83 files skipped due to complete coverage.


## Setup coverage badge

Below are examples of the badges you can use in your main branch `README` file.

### Direct image

[![Coverage badge](https://raw.githubusercontent.com/EloiSans/python-resource-engine/python-coverage-comment-action-data/badge.svg)](https://htmlpreview.github.io/?https://github.com/EloiSans/python-resource-engine/blob/python-coverage-comment-action-data/htmlcov/index.html)

This is the one to use if your repository is private or if you don't want to customize anything.

### [Shields.io](https://shields.io) Json Endpoint

[![Coverage badge](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/EloiSans/python-resource-engine/python-coverage-comment-action-data/endpoint.json)](https://htmlpreview.github.io/?https://github.com/EloiSans/python-resource-engine/blob/python-coverage-comment-action-data/htmlcov/index.html)

Using this one will allow you to [customize](https://shields.io/endpoint) the look of your badge.
It won't work with private repositories. It won't be refreshed more than once per five minutes.

### [Shields.io](https://shields.io) Dynamic Badge

[![Coverage badge](https://img.shields.io/badge/dynamic/json?color=brightgreen&label=coverage&query=%24.message&url=https%3A%2F%2Fraw.githubusercontent.com%2FEloiSans%2Fpython-resource-engine%2Fpython-coverage-comment-action-data%2Fendpoint.json)](https://htmlpreview.github.io/?https://github.com/EloiSans/python-resource-engine/blob/python-coverage-comment-action-data/htmlcov/index.html)

This one will always be the same color. It won't work for private repos. I'm not even sure why we included it.

## What is that?

This branch is part of the
[python-coverage-comment-action](https://github.com/marketplace/actions/python-coverage-comment)
GitHub Action. All the files in this branch are automatically generated and may be
overwritten at any moment.