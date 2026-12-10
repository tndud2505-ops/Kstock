# KSTOCK 2026-11-20 10:46 KST 일봉 패턴 상태

- 12개 모양 × 6개 개별 상태를 실제 UI에서 각각 선택 후 결과 count와 상태 경로 확인. 72개 중 49개 첫 상세·복귀도 확인, 19개 결과 0, 나머지 4개는 검색 count와 첫 링크까지만 확인. 패턴 차트 전체와 계산 공식은 아직 미검증.
- 예: 박스권 구조실패 2개, 조광피혁 004700 상세에 '박스권 · 구조 실패 · 종료' 표시, 같은 2개 목록 복귀. 쌍바닥 W 후보31·확인8·회귀4·실패37·도달5·만료0. 기본 혼합 상태는 이전 별도 단계와 겹치며 개별 상태로 추가 합산 안 함.
- 기존 84칸에서 부분72, 미실행12. '자료 부족'은 공개 일봉 진행상태 옵션에 없으며 개별 사례도 미검증. 주·월봉은 다른 상태 선택기(후보·확인/돌파 전/돌파·이탈 확인/무효), 모양 12개로 별도 96개 조합. 다른 UX/조합은 진행 중. 프로그램·설정 변경 없음.

## 개별 근거 (결과 수/첫 코드/상세·복귀 여부)
- range: forming=21/001630/상세·복귀 · confirmed=13/192390 · returned=9/029780 · failed=2/004700/상세·복귀 · reached=10/419120 · expired=21/019770
- double_bottom: forming=31/013990/상세·복귀 · confirmed=8/023600/상세·복귀 · returned=4/175140/상세·복귀 · failed=37/347000/상세·복귀 · reached=5/419120/상세·복귀 · expired=0
- double_top: forming=14/029780/상세·복귀 · confirmed=5/277070/상세·복귀 · returned=7/051360/상세·복귀 · failed=5/053030/상세·복귀 · reached=10/003550/상세·복귀 · expired=23/018310/상세·복귀
- head_shoulders: forming=1/126560/상세·복귀 · confirmed=4/047080/상세·복귀 · returned=0 · failed=1/093520/상세·복귀 · reached=5/041650/상세·복귀 · expired=12/299660/상세·복귀
- inverse_head_shoulders: forming=2/004990/상세·복귀 · confirmed=1/064800/상세·복귀 · returned=0 · failed=1/104200/상세·복귀 · reached=0 · expired=0
- ascending_triangle: forming=12/035250/상세·복귀 · confirmed=13/033130/상세·복귀 · returned=14/188040/상세·복귀 · failed=3/419120/상세·복귀 · reached=6/004410/상세·복귀 · expired=29/000640/상세·복귀
- descending_triangle: forming=26/008260/상세·복귀 · confirmed=37/019770/상세·복귀 · returned=26/267980/상세·복귀 · failed=30/056190/상세·복귀 · reached=11/059210/상세·복귀 · expired=56/019770/상세·복귀
- symmetrical_triangle: forming=21/053800/상세·복귀 · confirmed=54/013580/상세·복귀 · returned=30/054930/상세·복귀 · failed=30/000810/상세·복귀 · reached=10/069510/상세·복귀 · expired=84/258610/상세·복귀
- bull_flag: forming=0 · confirmed=0 · returned=0 · failed=1/044450/상세·복귀 · reached=0 · expired=0
- bear_flag: forming=2/139130/상세·복귀 · confirmed=4/228760/상세·복귀 · returned=4/052300/상세·복귀 · failed=5/014130/상세·복귀 · reached=0 · expired=6/389020/상세·복귀
- bull_pennant: forming=0 · confirmed=0 · returned=0 · failed=0 · reached=0 · expired=0
- bear_pennant: forming=0 · confirmed=6/007210/상세·복귀 · returned=1/041960/상세·복귀 · failed=4/054410/상세·복귀 · reached=0 · expired=2/036630/상세·복귀
