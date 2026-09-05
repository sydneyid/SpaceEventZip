import matplotlib.pyplot as plt

fig,ax = plt.subplots()

events=[1e2, 1e3, 1e4, 1e5, 1e6, 1e7]
orgfile=[2/1000,17/1000, 0.169,1.7,16.9,168.7]
compressedfile=[1/1000, 5/1000, 0.038,0.344,3.1,28.8]
ratio = [j/i for i,j in zip(orgfile,compressedfile)]
ax.plot(events, ratio,lw=3)
ax.set_xlabel('Event Rate',fontsize=16)
ax.set_xscale('log')
ax.set_ylabel('Compression Ratio',fontsize=16)
ax.set_title('Evaluating the Compression Ratio of Gaussian \n Noise at Different Event Rates',fontsize=18)
ax.tick_params(axis='both', which='major', labelsize=14)
plt.show()

